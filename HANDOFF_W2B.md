# Wave 2B handoff — full 68-month build (2021-03 .. 2026-10)

- Contract: `wave2b-local-2`
- Accumulator node: QUISON (`192.168.150.238`), `node_index=0`, `shard_id=merged`
- Provenance: `RUNNER_NAME=quison-local-w2b`, `GITHUB_RUN_ID=46150587100`, `TAILSCALE_IP=100.125.90.54`
- Stage dir on QuantStore: `C:\quantstore\data\w2b\full`
- Code on QuantStore: `C:\quantstore\data\w2b\code\{run_wave2b.py,stage_gate.py}`
- Earlier 2-month smoke evidence preserved at `C:\quantstore\data\w2b\_smoke_2m` (not promoted)

## What was built

`algos/fib_engine/run_wave2b.py` reads the six locked Wave 2A merges with typed, chunked
`pandas.read_csv` (explicit `float32`/`int64`, no `csv.DictReader`) and emits seven
LF-terminated gzip CSV artifacts. `pyarrow` is unavailable on QUISON, so the Parquet
fallback is used.

Inputs (hard-wired; Alpha's validated 30m copy is used, Beta's 30m NPZ is truncated):

| TF | Source |
|---|---|
| 5m | `C:\quantstore\data\beta\beta-master\w2a\merge-5m` |
| 15m | `C:\quantstore\data\beta\beta-master\w2a\merge-15m` |
| 30m | `C:\quantstore\data\alpha\alpha-master\w1\merge-30m` |
| 1h | `C:\quantstore\data\alpha\alpha-master\w1\merge-1h` |
| 4h | `C:\quantstore\data\alpha\alpha-master\w1\merge-4h` |
| 6h | `C:\quantstore\data\alpha\alpha-master\w1\merge-6h` |

**Part A — causal cascade alignment.** For each execution TF (5m/15m/30m), every higher
context TF is joined with `np.searchsorted(h_close, t_close, side="right") - 1`, so only
already-closed higher bars are visible. Pre-history rows before the first valid 6h close
are dropped and counted. Higher-TF state features (`dpoc`, `asymmetry`, `va_width`,
`fourier_decay_slope`, `gibbs_jump_residual`, `odd_even_harmonic_ratio`, `low_dwell`,
`high_dwell`, `regime`) are attached and a direction/regime Cascade Confluence Score is
computed.

**Part B — deterministic causal anchor vault.** Anchor IDs are
`sha256(window_key)[:16]`. The anchor bank is restricted to train months
(2021-03..2024-12); queries run across all 68 months. Matching uses L2-normalized
160-point curves and block `Q @ A.T` products (chunks bounded by 64M similarity
elements), with no Python Fréchet loops. An anchor is eligible only when
`t_close_anchor + 4 * tf_ms <= t_open_query`, so its forward outcome is fully realized
before the query opens. Top-K (`K=25`) stats emitted: `mean_fwd_2_0`, `mean_fwd_4_0`,
`win_rate_pos`, `mean_mfe`, `mean_mae`, `mean_sim`.

## Runtime

| Measure | Value |
|---|---|
| Script elapsed | **428.277 s** |
| Wall elapsed | **428.93 s** |
| Peak RSS | **2,102.7 MB** (< 3.5 GB budget) |
| Free RAM at end | 6,186.2 MB |

## Gate and causality audit

`python tools/stage_gate.py --stage-dir C:\quantstore\data\w2b\full --expected-months 68`
→ **GATE PASS, exit 0**, `7 artifacts, 6 checks, shard=merged`, manifest written to
`C:\quantstore\data\w2b\full\manifest.sha256`.

| Assertion | Result |
|---|---|
| `checks_failed` | 0 |
| `future_bar_violations` | **0** |
| `unrealized_anchor_violations` | **0** |
| `nan_rate` (all 7 outputs) | **0.0** |
| `timestamp_equality_proof` | **1000/1000** |
| Pre-history dropped (5m/15m/30m) | 82 / 26 / 12 |
| Vault dropped (30m/1h/4h/6h) | 34 / 34 / 34 / 34 |

The hardened gate was also run against the corrupt Beta `merge-30m` with `--dry-run`:
exit 1 with `npz is not a valid ZIP archive` and `BadZipFile: File is not a zip file`.
No manifest was written to that locked directory.

## Exact rows, split counts and sizes

Splits: `train` 2021-03..2024-12, `val` 2025-01..2025-12, `test` 2026-01..2026-10.

| Artifact | Rows | train | val | test | Size (bytes) |
|---|---:|---:|---:|---:|---:|
| `cascade_5m.csv.gz` | 1,179,310 | 802,701 | 210,187 | 166,422 | 88,125,989 |
| `cascade_15m.csv.gz` | 393,050 | 267,531 | 70,051 | 55,468 | 32,432,407 |
| `cascade_30m.csv.gz` | 196,471 | 133,733 | 35,014 | 27,724 | 14,919,367 |
| `vault_30m.csv.gz` | 196,449 | 133,711 | 35,014 | 27,724 | 10,732,676 |
| `vault_1h.csv.gz` | 98,147 | 66,799 | 17,496 | 13,852 | 5,319,740 |
| `vault_4h.csv.gz` | 24,413 | 16,609 | 4,356 | 3,448 | 1,337,591 |
| `vault_6h.csv.gz` | 16,219 | 11,031 | 2,896 | 2,292 | 880,144 |

Vault row counts are 34 below the source catalog row counts because the first 34 windows
have fewer than 25 fully realized train anchors (the train-only bank starts at 2021-03).
Queries in `val` and `test` are present and use only train anchors.

## Pre-flight verification of the all-months query path

Before the full run, `--months 2026-09,2026-10` was executed into a scratch directory:
`checks_failed=0`, `future_bar_violations=0`, `unrealized_anchor_violations=0`,
`vault_dropped=0` for all four vault TFs, confirming test-period queries match only
fully realized train anchors. The scratch directory was deleted afterwards.

## Safety and promotion scope

- `worker_node.py` (PID 39260, port 5555) was not restarted, stopped or modified.
- No locked Wave 2A file under `alpha/`, `beta/` or `ticks/` was written or deleted.
- SSH, Tailscale, MEGA and live MT5/`ChartReaderEA` were untouched; `mega_enabled: false`.
- Git promotion is metadata-only: `run_wave2b.py`, `stage_gate.py`,
  `runs/w2b/metrics_and_checks.json`, `runs/w2b/manifest.sha256`, and this handoff.
- The heavy `.csv.gz` artifacts remain on QuantStore and are never committed.
- The same two source files are mirrored byte-identically to `joy-yves/ts-rdp` `quant/beta`.

The metadata files committed here are byte-identical (SHA-256 verified) to the gate-
verified copies in `C:\quantstore\data\w2b\full`.
