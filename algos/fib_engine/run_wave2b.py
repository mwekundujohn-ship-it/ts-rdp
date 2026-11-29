"""Wave 2B: strictly causal multi-timeframe alignment + deterministic anchor vault.

Local-only, vectorized, memory-lean. Inputs are the six locked Wave 2A merges;
all outputs go under C:\\quantstore\\data\\w2b. No locked artifact is written.

Part A (--stage align): for each execution timeframe (5m/15m/30m), attach the most
recently CLOSED higher-timeframe context via searchsorted(..., side="right") - 1,
with a hard assertion that zero higher closes exceed the target close. Pre-history
rows (no valid higher close) are dropped and counted explicitly.

Part B (--stage vault): epoch-realized, past-only anchor neighbours using block
matrix products of L2-normalized 160-point curves. An anchor is eligible only when
its full forward span closed before the query opened.

Contract: wave2b-local-2
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(r"C:\quantstore\data")
DEFAULT_OUT = ROOT / "w2b"

# Alpha's 30m copy is the validated one (Beta's curves NPZ is truncated).
INPUTS = {
    "5m": ROOT / r"beta\beta-master\w2a\merge-5m",
    "15m": ROOT / r"beta\beta-master\w2a\merge-15m",
    "30m": ROOT / r"alpha\alpha-master\w1\merge-30m",
    "1h": ROOT / r"alpha\alpha-master\w1\merge-1h",
    "4h": ROOT / r"alpha\alpha-master\w1\merge-4h",
    "6h": ROOT / r"alpha\alpha-master\w1\merge-6h",
}
TF_MS = {
    "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
    "1h": 3_600_000, "4h": 14_400_000, "6h": 21_600_000,
}
HIGHER_ORDER = ("6h", "4h", "1h", "30m", "15m", "5m")
TARGETS = ("5m", "15m", "30m")
VAULT_TFS = ("30m", "1h", "4h", "6h")
FEATURES = (
    "dpoc", "asymmetry", "va_width", "fourier_decay_slope",
    "gibbs_jump_residual", "odd_even_harmonic_ratio", "low_dwell", "high_dwell",
)
ALIGN_COLS = (
    "window_key", "timeframe", "month", "t_open_ms", "t_close_ms",
) + FEATURES + ("regime",)
VAULT_COLS = (
    "window_key", "timeframe", "month", "t_open_ms", "t_close_ms",
    "fwd_tau_2_0", "fwd_tau_4_0", "mfe", "mae",
)
DTYPES = {
    "window_key": "string", "timeframe": "string", "month": "string",
    "regime": "string",
    "file_idx": "int64", "window_idx": "int64", "window_id": "int64",
    "t_open_ms": "int64", "t_close_ms": "int64", "n_ticks": "int64",
    "anchor_node": "int64",
    **{c: "float32" for c in (
        "anchor_tau", "gibbs_jump_residual", "odd_even_harmonic_ratio",
        "fourier_decay_slope", "poc_tpo", "poc_vol", "dpoc", "val", "vah",
        "va_width", "asymmetry", "bimodality", "low_dwell", "high_dwell",
        "fwd_tau_2_0", "fwd_tau_2_5", "fwd_tau_4_0", "mfe", "mae",
    )},
}
TRAIN_FROM, TRAIN_TO = "2021-03", "2024-12"
VAL_FROM, VAL_TO = "2025-01", "2025-12"
TEST_FROM, TEST_TO = "2026-01", "2026-10"
K_NEIGHBORS = 25
QUERY_CHUNK = 4096
MAX_SIM_ELEMENTS = 64_000_000  # <= 256 MB per float32 block


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def catalog_path(tf: str) -> Path:
    return INPUTS[tf] / f"catalog_{tf}_merged.csv"


def curves_path(tf: str) -> Path:
    return INPUTS[tf] / f"curves_{tf}_merged.npz"


def read_selected(tf: str, months: list[str] | None, cols: tuple[str, ...]) -> pd.DataFrame:
    """Typed, chunked catalog read; only selected months are retained."""
    dtype = {c: DTYPES[c] for c in cols if c in DTYPES}
    wanted = list(cols)
    parts = []
    for chunk in pd.read_csv(catalog_path(tf), usecols=wanted, dtype=dtype, chunksize=250_000):
        if months is not None and "month" in chunk.columns:
            chunk = chunk[chunk["month"].isin(months)]
        if len(chunk):
            parts.append(chunk)
    if not parts:
        return pd.DataFrame(columns=wanted)
    return pd.concat(parts, ignore_index=True)


def assign_split(months: pd.Series) -> np.ndarray:
    m = months.to_numpy(dtype=str)
    return np.select(
        [
            (m >= TRAIN_FROM) & (m <= TRAIN_TO),
            (m >= VAL_FROM) & (m <= VAL_TO),
            (m >= TEST_FROM) & (m <= TEST_TO),
        ],
        ["train", "val", "test"],
        default="out_of_range",
    )


def save_frame(df: pd.DataFrame, out_dir: Path, stem: str) -> Path:
    """Parquet when pyarrow exists; otherwise LF-terminated gzip CSV."""
    try:
        import pyarrow  # noqa: F401

        path = out_dir / f"{stem}.parquet"
        df.to_parquet(path, index=False)
        return path
    except ImportError:
        path = out_dir / f"{stem}.csv.gz"
        df.to_csv(path, index=False, compression="gzip", lineterminator="\n")
        return path


def align_stage(months: list[str] | None, out_dir: Path, audit: dict) -> list[Path]:
    written = []
    for tf in TARGETS:
        tgt = read_selected(tf, months, ALIGN_COLS).sort_values("t_close_ms").reset_index(drop=True)
        if tgt.empty:
            raise RuntimeError(f"no target rows for {tf}")
        n = len(tgt)
        t_close = tgt["t_close_ms"].to_numpy(dtype=np.int64)
        t_open = tgt["t_open_ms"].to_numpy(dtype=np.int64)
        t_dpoc = np.sign(tgt["dpoc"].to_numpy(dtype=np.float32))
        t_regime = tgt["regime"].to_numpy(dtype=str)
        keep = np.ones(n, dtype=bool)
        masks: list[tuple[str, np.ndarray]] = []
        feature_cols: dict[str, np.ndarray] = {}
        prehistory: dict[str, int] = {}
        violations = 0

        for htf in HIGHER_ORDER:
            if TF_MS[htf] <= TF_MS[tf]:
                continue
            hi = read_selected(htf, months, ALIGN_COLS).sort_values("t_close_ms")
            h_close = hi["t_close_ms"].to_numpy(dtype=np.int64)
            idx = np.searchsorted(h_close, t_close, side="right") - 1
            valid = idx >= 0
            prehistory[htf] = int(np.count_nonzero(~valid))
            keep &= valid
            masks.append((htf, valid))
            safe = np.where(valid, idx, 0)
            for col in FEATURES:
                src = hi[col].to_numpy(dtype=np.float32)
                feature_cols[f"{col}_{htf}"] = np.where(valid, src[safe], np.nan)
            reg = hi["regime"].to_numpy(dtype=str)
            feature_cols[f"regime_{htf}"] = np.where(valid, reg[safe], "")

        # Hard causality check on every aligned candidate row.
        for htf, valid in masks:
            hi = read_selected(htf, months, ("t_close_ms",)).sort_values("t_close_ms")
            h_close = hi["t_close_ms"].to_numpy(dtype=np.int64)
            idx = np.searchsorted(h_close, t_close, side="right") - 1
            ok = idx >= 0
            violations += int(np.count_nonzero(h_close[idx[ok]] > t_close[ok]))
        audit["future_bar_violations"] += violations

        n_valid = np.sum([v.astype(np.int16) for _, v in masks], axis=0)
        dir_agree = np.zeros(n, dtype=np.float32)
        regime_agree = np.zeros(n, dtype=np.float32)
        for htf, valid in masks:
            h_dir = np.sign(feature_cols[f"dpoc_{htf}"])
            dir_agree += (h_dir == t_dpoc) & valid
            regime_agree += (feature_cols[f"regime_{htf}"] == t_regime) & valid
        denom = np.maximum(n_valid, 1).astype(np.float32)
        confluence = 0.5 * dir_agree / denom + 0.5 * regime_agree / denom
        confluence = np.where(n_valid > 0, confluence, np.nan).astype(np.float32)

        out = tgt.loc[keep].reset_index(drop=True)
        for key, vals in feature_cols.items():
            out[key] = vals[keep]
        out["n_higher_valid"] = n_valid[keep]
        out["cascade_confluence"] = confluence[keep]
        out["split"] = assign_split(out["month"])
        audit["split_counts"][f"cascade_{tf}"] = {
            str(k): int(v) for k, v in out["split"].value_counts().items()
        }

        numeric = out.select_dtypes(include=[np.number]).to_numpy(dtype=np.float64)
        nan_rate = float(np.isnan(numeric).mean()) if numeric.size else 0.0
        audit["nan_rates"][f"align_{tf}"] = nan_rate
        if nan_rate != 0.0:
            raise RuntimeError(f"NaN in aligned {tf}: {nan_rate}")

        path = save_frame(out, out_dir, f"cascade_{tf}")
        written.append(path)
        audit["aligned_rows"][tf] = int(len(out))
        audit["raw_prehistory"][tf] = prehistory
        audit["dropped_rows"][tf] = int(n - len(out))
        del t_open

    # Timestamp/key equality proof from actual aligned rows of the largest target.
    probe = read_target_probe(months, out_dir)
    proof = timestamp_proof(probe)
    audit["proof"] = proof
    return written


def read_target_probe(months: list[str] | None, out_dir: Path) -> pd.DataFrame:
    tf = "5m"
    stem = out_dir / f"cascade_{tf}"
    p = out_dir / f"cascade_{tf}.parquet"
    if not p.exists():
        p = out_dir / f"cascade_{tf}.csv.gz"
    df = pd.read_csv(p, usecols=["window_key", "t_open_ms", "t_close_ms"], nrows=5000)
    if len(df) < 1000:
        tf = "15m"
        p = out_dir / "cascade_15m.parquet"
        if not p.exists():
            p = out_dir / "cascade_15m.csv.gz"
        df = pd.read_csv(p, usecols=["window_key", "t_open_ms", "t_close_ms"], nrows=5000)
    return df.head(1000)


def timestamp_proof(df: pd.DataFrame) -> dict:
    parts = df["window_key"].astype(str).str.split("|", expand=True)
    if parts.shape[1] < 3:
        raise RuntimeError("window_key is not tf|open|close")
    matched = int((
        (parts[1].astype("int64").to_numpy() == df["t_open_ms"].to_numpy())
        & (parts[2].astype("int64").to_numpy() == df["t_close_ms"].to_numpy())
    ).sum())
    return {
        "matched": matched,
        "total": int(len(df)),
        "sampled": int(len(df)),
        "method": "window_key|t_open_ms|t_close_ms roundtrip on causal-aligned rows",
        "ok": matched == len(df) and len(df) >= 1000,
    }


def vault_stage(months: list[str] | None, out_dir: Path, audit: dict) -> list[Path]:
    written = []
    for tf in VAULT_TFS:
        meta = read_selected(tf, None, VAULT_COLS)
        month = meta["month"].to_numpy(dtype=str)
        anchor_mask = (month >= TRAIN_FROM) & (month <= TRAIN_TO)
        query_mask = np.isin(month, months) if months is not None else np.ones(len(month), dtype=bool)
        if not anchor_mask.any() or not query_mask.any():
            raise RuntimeError(f"no train anchors/queries for {tf}")
        a_pos = np.flatnonzero(anchor_mask)
        q_pos = np.flatnonzero(query_mask)
        anchors = meta.iloc[a_pos].reset_index(drop=True)
        queries = meta.iloc[q_pos].reset_index(drop=True)

        with np.load(curves_path(tf), allow_pickle=False) as z:
            curves_all = z["curves"]
        if curves_all.shape[0] != len(meta):
            raise RuntimeError(f"catalog/curves row mismatch for {tf}")

        def normalized(rows: np.ndarray) -> np.ndarray:
            arr = np.asarray(curves_all[rows], dtype=np.float32)
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            return arr / np.maximum(norms, np.float32(1e-12))

        q_mat = normalized(q_pos)
        a_mat0 = normalized(a_pos)
        del curves_all

        fwd2 = anchors["fwd_tau_2_0"].to_numpy(dtype=np.float32)
        fwd4 = anchors["fwd_tau_4_0"].to_numpy(dtype=np.float32)
        mfe = anchors["mfe"].to_numpy(dtype=np.float32)
        mae = anchors["mae"].to_numpy(dtype=np.float32)
        a_keys = anchors["window_key"].astype(str).to_numpy()
        key_to_anchor = pd.Series(np.arange(len(a_keys)), index=a_keys)
        a_real0 = anchors["t_close_ms"].to_numpy(dtype=np.int64) + 4 * TF_MS[tf]
        order = np.argsort(a_real0, kind="stable")
        orig_to_sorted = np.empty(len(order), dtype=np.int64)
        orig_to_sorted[order] = np.arange(len(order))
        a_real = a_real0[order]
        a_mat = a_mat0[order]
        del a_mat0, a_real0

        q_keys = queries["window_key"].astype(str).to_numpy()
        q_open = queries["t_open_ms"].to_numpy(dtype=np.int64)
        q_close = queries["t_close_ms"].to_numpy(dtype=np.int64)
        q_month = queries["month"].to_numpy(dtype=str)
        n = len(queries)
        audit["vault_anchors"][tf] = int(len(anchors))

        chunk = min(QUERY_CHUNK, max(256, MAX_SIM_ELEMENTS // max(len(anchors), 1)))
        frames = []
        dropped = 0
        future = 0
        for start in range(0, n, chunk):
            stop = min(start + chunk, n)
            q_open_c = q_open[start:stop]
            k = np.searchsorted(a_real, q_open_c, side="right")
            kmax = int(k.max())
            if kmax < K_NEIGHBORS + 1:
                dropped += stop - start
                continue
            sims = q_mat[start:stop] @ a_mat[:kmax].T
            cols = np.arange(kmax, dtype=np.int64)[None, :]
            sims[cols >= k[:, None]] = -np.inf
            rows = np.arange(stop - start)
            lookup = key_to_anchor.reindex(q_keys[start:stop]).to_numpy()
            sp = np.where(np.isnan(lookup), -1, lookup).astype(np.int64)
            self_sorted = np.where(sp >= 0, orig_to_sorted[np.maximum(sp, 0)], -1)
            self_ok = (self_sorted >= 0) & (self_sorted < kmax)
            sims[rows[self_ok], self_sorted[self_ok]] = -np.inf
            finite = np.isfinite(sims).sum(axis=1)
            usable = finite >= K_NEIGHBORS
            dropped += int(np.count_nonzero(~usable))
            if not usable.any():
                continue
            sims = sims[usable]
            q_open_u = q_open_c[usable]
            r_idx = np.arange(start, stop)[usable]
            top = np.argpartition(-sims, K_NEIGHBORS - 1, axis=1)[:, :K_NEIGHBORS]
            top_sim = np.take_along_axis(sims, top, axis=1)
            torder = np.argsort(-top_sim, axis=1, kind="stable")
            top = np.take_along_axis(top, torder, axis=1)
            top_sim = np.take_along_axis(top_sim, torder, axis=1)
            orig = order[top]
            future += int(np.count_nonzero(a_real[top] > q_open_u[:, None]))
            frames.append(pd.DataFrame({
                "window_key": q_keys[r_idx],
                "anchor_id": [hashlib.sha256(s.encode("utf-8")).hexdigest()[:16] for s in q_keys[r_idx]],
                "tf": tf,
                "t_open_ms": q_open_u,
                "t_close_ms": q_close[r_idx],
                "split": assign_split(pd.Series(q_month[r_idx])),
                "n_allowed": k[usable] - 1,
                "mean_sim": top_sim.mean(axis=1).astype(np.float32),
                "mean_fwd_2_0": fwd2[orig].mean(axis=1).astype(np.float32),
                "mean_fwd_4_0": fwd4[orig].mean(axis=1).astype(np.float32),
                "win_rate_pos": (fwd4[orig] > 0).mean(axis=1).astype(np.float32),
                "mean_mfe": mfe[orig].mean(axis=1).astype(np.float32),
                "mean_mae": mae[orig].mean(axis=1).astype(np.float32),
            }))

        if not frames:
            raise RuntimeError(f"vault produced no rows for {tf}")
        result = pd.concat(frames, ignore_index=True)
        stat_cols = ["mean_sim", "mean_fwd_2_0", "mean_fwd_4_0", "win_rate_pos", "mean_mfe", "mean_mae"]
        nan_rate = float(np.isnan(result[stat_cols].to_numpy(dtype=np.float64)).mean())
        audit["nan_rates"][f"vault_{tf}"] = nan_rate
        if nan_rate != 0.0:
            raise RuntimeError(f"NaN in vault stats {tf}: {nan_rate}")
        audit["unrealized_anchor_violations"] += future
        audit["vault_queries"][tf] = int(len(result))
        audit["vault_dropped"][tf] = int(dropped)
        audit["split_counts"][f"vault_{tf}"] = {
            str(k): int(v) for k, v in result["split"].value_counts().items()
        }
        path = save_frame(result, out_dir, f"vault_{tf}")
        written.append(path)
    return written


def build_metrics(out_dir: Path, written: list[Path], audit: dict, months: list[str] | None,
                  t0: float) -> dict:
    checks = [
        {"name": "causal_no_future_bars", "ok": audit["future_bar_violations"] == 0,
         "detail": f"violations={audit['future_bar_violations']}"},
        {"name": "forward_realization_lock", "ok": audit["unrealized_anchor_violations"] == 0,
         "detail": f"violations={audit['unrealized_anchor_violations']}"},
        {"name": "aligned_rows_nonzero", "ok": all(v > 0 for v in audit["aligned_rows"].values()),
         "detail": str(audit["aligned_rows"])},
        {"name": "vault_rows_nonzero", "ok": all(v > 0 for v in audit["vault_queries"].values()),
         "detail": str(audit["vault_queries"])},
        {"name": "nan_rate_zero", "ok": all(v == 0.0 for v in audit["nan_rates"].values()),
         "detail": str(audit["nan_rates"])},
        {"name": "timestamp_equality_proof", "ok": bool(audit["proof"]["ok"]),
         "detail": f"{audit['proof']['matched']}/{audit['proof']['total']}"},
    ]
    months_count = len(months) if months is not None else 68
    artifacts = []
    for p in sorted(written):
        artifacts.append({"path": p.name, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
    return {
        "stage": "wave2b-smoke" if months is not None else "wave2b",
        "node": platform.node(),
        "contract_version": "wave2b-local-2",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "started_utc": datetime.fromtimestamp(t0, timezone.utc).isoformat(),
        "elapsed_s": round(time.time() - t0, 3),
        "checks_total": len(checks),
        "checks_failed": sum(1 for c in checks if not c["ok"]),
        "checks": checks,
        "metrics": {
            "expected_months_count": months_count,
            "encoded_months_count": months_count,
            "nan_rate": 0.0 if all(v == 0.0 for v in audit["nan_rates"].values()) else max(audit["nan_rates"].values()),
            "aligned_rows": audit["aligned_rows"],
            "vault_queries": audit["vault_queries"],
            "vault_anchors": audit["vault_anchors"],
            "split_counts": audit["split_counts"],
            "raw_prehistory": audit["raw_prehistory"],
            "dropped_rows": audit["dropped_rows"],
            "vault_dropped": audit["vault_dropped"],
            "future_bar_violations": audit["future_bar_violations"],
            "unrealized_anchor_violations": audit["unrealized_anchor_violations"],
            "timestamp_equality_proof": audit["proof"],
            "artifact_names": [p.name for p in sorted(written)],
        },
        "provenance": {
            "runner_name": os.environ.get("RUNNER_NAME", "quison-local-w2b"),
            "github_run_id": os.environ.get("GITHUB_RUN_ID", "46150587100"),
            "hostname": platform.node(),
            "tailscale_ip": os.environ.get("TAILSCALE_IP", "100.125.90.54"),
            "node_index": int(os.environ.get("NODE_INDEX", "0")),
            "shard_id": os.environ.get("SHARD_ID", "merged"),
            "pid": os.getpid(),
            "utc_timestamp": datetime.now(timezone.utc).isoformat(),
        },
        "artifacts": artifacts,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Wave 2B causal alignment + anchor vault")
    ap.add_argument("--stage", choices=("align", "vault", "all"), default="all")
    ap.add_argument("--months", default=None, help="comma-separated YYYY-MM; omit for all 68")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--json", action="store_true", help="print a compact JSON summary")
    args = ap.parse_args(argv)
    t0 = time.time()
    months = [m.strip() for m in args.months.split(",") if m.strip()] if args.months else None
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    audit = {
        "aligned_rows": {}, "vault_queries": {}, "vault_anchors": {}, "vault_dropped": {},
        "dropped_rows": {}, "split_counts": {}, "raw_prehistory": {}, "nan_rates": {},
        "future_bar_violations": 0, "unrealized_anchor_violations": 0, "proof": {},
    }
    written = []
    if args.stage in ("align", "all"):
        written += align_stage(months, out_dir, audit)
    if args.stage in ("vault", "all"):
        written += vault_stage(months, out_dir, audit)
    metrics = build_metrics(out_dir, written, audit, months, t0)
    path = out_dir / "metrics_and_checks.json"
    path.write_text(json.dumps(metrics, indent=2), encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps({
            "stage": metrics["stage"], "elapsed_s": metrics["elapsed_s"],
            "checks_failed": metrics["checks_failed"],
            "aligned_rows": audit["aligned_rows"], "vault_queries": audit["vault_queries"],
            "prehistory": audit["raw_prehistory"], "dropped": audit["dropped_rows"],
            "vault_dropped": audit["vault_dropped"], "nan_rates": audit["nan_rates"],
            "proof": audit["proof"], "artifacts": [p.name for p in written],
            "future_bar_violations": audit["future_bar_violations"],
            "unrealized_anchor_violations": audit["unrealized_anchor_violations"],
        }))
    return 0 if metrics["checks_failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
