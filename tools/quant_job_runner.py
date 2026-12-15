#!/usr/bin/env python3
"""quant_job_runner.py — stdlib-only runner for queued quant jobs.

Usage:
    python tools/quant_job_runner.py [--job-id JOB_ID] [--root PATH]

With no --job-id, every jobs/queued/*/manifest.json is scanned chronologically
and all jobs without jobs/completed/<job_id>/RESULTS.json are executed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

JOB_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DEFAULT_SOFT_TIMEOUT_SEC = 330 * 60  # 330 minutes
MAX_NIM_RETRIES = 3                  # hard cap
NIM_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
DEFAULT_NEMOTRON_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
MAX_REPORT_CHARS = 8000
MAX_CAPTURE_CHARS = 20000

HASH_KEYS = {
    "spec.json": "spec_sha256",
    "run_sweep.py": "script_sha256",
    "verify_assertions.py": "assertions_sha256",
}

SECRET_PATTERNS = [
    (re.compile(r"\bnvapi-[A-Za-z0-9_-]+", re.IGNORECASE), "[REDACTED_NVAPI]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"(?im)^(\s*(?:[A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|APIKEY|ACCESS_KEY|PRIVATE_KEY|JWT|BEARER|CREDENTIALS)[A-Z0-9_]*)\s*=\s*)([^\r\n#]+)"), r"\1[REDACTED]"),
]
SENSITIVE_NAME_RE = re.compile(r"(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|APIKEY|ACCESS_KEY|PRIVATE_KEY|JWT|BEARER|CREDENTIALS|KEY)", re.IGNORECASE)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _secret_env_values() -> list[str]:
    vals = [v for k, v in os.environ.items() if v and len(v) >= 6 and SENSITIVE_NAME_RE.search(k)]
    return sorted(set(vals), key=len, reverse=True)


def redact_text(text: Any) -> str:
    if not isinstance(text, str):
        text = str(text)
    out = text
    for pat, repl in SECRET_PATTERNS:
        out = pat.sub(repl, out)
    for value in _secret_env_values():
        out = out.replace(value, "[REDACTED]")
    return out


def redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    return obj


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(redact_obj(obj), f, ensure_ascii=False, indent=2)
        f.write("\n")


def verify_hashes(job_dir: Path, manifest: dict[str, Any], only: set[str] | None = None) -> dict[str, Any]:
    """Compare on-disk SHA-256 of the three protected inputs with the manifest."""
    hashes = manifest.get("hashes")
    if not isinstance(hashes, dict):
        hashes = {}
    out: dict[str, Any] = {}
    for fname, key in HASH_KEYS.items():
        if only is not None and fname not in only:
            continue
        expected = hashes.get(key, manifest.get(key))
        path = Path(job_dir) / fname
        if expected is None:
            out[fname] = {"ok": False, "reason": "missing_hash_in_manifest"}
            continue
        if not path.is_file():
            out[fname] = {"ok": False, "reason": "missing_file", "expected": str(expected)}
            continue
        actual = sha256_file(path)
        out[fname] = {
            "ok": actual.lower() == str(expected).lower(),
            "expected": str(expected),
            "actual": actual,
        }
    return out


def discover_jobs(root: Path) -> list[str]:
    """Return queued job ids sorted chronologically (manifest timestamp, then mtime)."""
    queued = Path(root) / "jobs" / "queued"
    found: list[tuple[float, str]] = []
    if not queued.is_dir():
        return []
    for manifest_path in queued.glob("*/manifest.json"):
        job_id = manifest_path.parent.name
        if not JOB_ID_RE.match(job_id):
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
        ts = str(manifest.get("created_at_utc") or "") if isinstance(manifest, dict) else ""
        try:
            sort_key = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except Exception:
            sort_key = manifest_path.stat().st_mtime
        found.append((sort_key, job_id))
    found.sort(key=lambda item: (item[0], item[1]))
    return [jid for _, jid in found]


def run_python_script(script: Path, args: list[Any], timeout_sec: float = DEFAULT_SOFT_TIMEOUT_SEC,
                      cwd: Path | None = None) -> dict[str, Any]:
    """Run a python script with a *soft* timeout: terminate, then kill if needed."""
    cmd = [sys.executable, str(script)] + [str(a) for a in args]
    started = utc_now()
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            env=os.environ.copy(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except Exception as exc:
        return {
            "cmd": cmd,
            "returncode": None,
            "timed_out": False,
            "stdout": "",
            "stderr": redact_text(str(exc)),
            "spawn_failed": True,
            "started_at_utc": started,
            "finished_at_utc": utc_now(),
        }

    timed_out = False
    try:
        out, err = proc.communicate(timeout=max(1, float(timeout_sec)))
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.terminate()
        try:
            out, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
    return {
        "cmd": cmd,
        "returncode": proc.returncode,
        "timed_out": timed_out,
        "stdout": redact_text((out or "")[-MAX_CAPTURE_CHARS:]),
        "stderr": redact_text((err or "")[-MAX_CAPTURE_CHARS:]),
        "started_at_utc": started,
        "finished_at_utc": utc_now(),
    }


def extract_python_code(content: str) -> str | None:
    """Pull the first fenced python block out of an LLM reply (fallback: raw code)."""
    match = re.search(r"```(?:python|py)?\s*\n(.*?)```", content or "", re.DOTALL | re.IGNORECASE)
    if match and match.group(1).strip():
        return match.group(1).strip() + "\n"
    if re.search(r"(?m)^\s*(?:import|from|def)\s", content or ""):
        return content.strip() + "\n"
    return None


def nim_patch_script(script_text: str, failure: dict[str, Any]) -> dict[str, Any]:
    """Bounded NIM self-heal. Never touches the original script: returns patch text only."""
    api_key = os.environ.get("NVIDIA_NIM_API_KEY", "").strip()
    if not api_key:
        return {"attempted": False, "ok": False, "reason": "NVIDIA_NIM_API_KEY_not_set"}
    model = os.environ.get("NEMOTRON_MODEL", "").strip() or DEFAULT_NEMOTRON_MODEL
    prompt = (
        "You are repairing a Python sweep script. Return ONLY one fenced ```python code block "
        "containing the complete corrected script. Do not modify the spec or verification files. "
        "Never print secrets.\n\n"
        "=== run_sweep.py ===\n" + (script_text or "")[:20000] + "\n"
        "=== failure stdout ===\n" + str(failure.get("stdout") or "")[-4000:] + "\n"
        "=== failure stderr ===\n" + str(failure.get("stderr") or "")[-4000:] + "\n"
    )
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 8192,
        "stream": False,
    }
    data = json.dumps(body).encode("utf-8")
    last_error = "unknown_error"
    for attempt in range(1, MAX_NIM_RETRIES + 1):
        try:
            req = urllib.request.Request(
                NIM_URL,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + api_key,
                    "User-Agent": "quant-job-runner/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                raw = resp.read(2_000_000)
            payload = json.loads(raw.decode("utf-8", errors="replace"))
            content = payload["choices"][0]["message"]["content"]
            code = extract_python_code(str(content))
            if code:
                return {"attempted": True, "ok": True, "attempt": attempt, "code": code, "model": model}
            last_error = "no_python_code_block"
        except Exception as exc:
            last_error = redact_text(str(exc))[:500]
    return {"attempted": True, "ok": False, "attempts": MAX_NIM_RETRIES, "error": last_error, "model": model}


def build_report(result: dict[str, Any]) -> str:
    lines = [
        "# Quant job report: " + str(result.get("job_id")),
        "",
        "- Status: " + str(result.get("status")),
        "- Started: " + str(result.get("started_at_utc")),
        "- Finished: " + str(result.get("finished_at_utc")),
        "- Root: " + str(result.get("root")),
    ]
    events = result.get("events") or []
    if events:
        lines.append("- Events: " + ", ".join(str(e) for e in events))
    for key in ("hash_check", "sweep", "self_heal", "post_heal_hash_check", "self_heal_sweep",
                "post_heal_run_hash_check", "verification", "verify_output"):
        if key not in result:
            continue
        try:
            blob = json.dumps(result[key], ensure_ascii=False, indent=2)
        except Exception:
            blob = str(result[key])
        lines.extend(["", "## " + key, "```json", blob[:3000], "```"])
    return redact_text("\n".join(lines))


def run_one_job(job_id: str, root: Path | str | None = None,
                soft_timeout_sec: float = DEFAULT_SOFT_TIMEOUT_SEC) -> dict[str, Any]:
    """Execute one queued job; always write RESULTS.json and REPORT.md."""
    root = Path(root or os.environ.get("QUANT_JOB_ROOT") or Path.cwd()).resolve()
    result: dict[str, Any] = {
        "job_id": str(job_id),
        "status": "unknown",
        "started_at_utc": utc_now(),
        "root": str(root),
        "events": [],
    }
    completed_dir = root / "jobs" / "completed" / str(job_id)
    results_path = completed_dir / "RESULTS.json"
    report_path = completed_dir / "REPORT.md"

    def finalize(status: str, **extra: Any) -> dict[str, Any]:
        result["status"] = status
        result["finished_at_utc"] = utc_now()
        result.update(extra)
        write_json(results_path, result)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(build_report(result)[:MAX_REPORT_CHARS], encoding="utf-8", newline="\n")
        return result

    if not JOB_ID_RE.match(str(job_id)):
        return finalize("invalid_job_id")

    job_dir = root / "jobs" / "queued" / str(job_id)
    manifest_path = job_dir / "manifest.json"
    if not manifest_path.is_file():
        return finalize("manifest_missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return finalize("manifest_invalid", manifest_error=redact_text(str(exc)))
    if not isinstance(manifest, dict):
        return finalize("manifest_invalid", manifest_error="manifest_not_object")
    if manifest.get("job_id") not in (None, str(job_id)):
        return finalize("job_id_mismatch")

    hash_check = verify_hashes(job_dir, manifest)
    result["hash_check"] = hash_check
    if not all(v.get("ok") for v in hash_check.values()):
        result["events"].append("integrity_violation_before_run")
        return finalize("integrity_violation")

    spec_path = job_dir / "spec.json"
    sweep_path = job_dir / "run_sweep.py"
    verify_path = job_dir / "verify_assertions.py"

    work_dir = root / "jobs" / "work" / str(job_id)
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    result["work_dir"] = str(work_dir)

    sweep = run_python_script(sweep_path, ["--spec", spec_path, "--out", work_dir], soft_timeout_sec)
    result["sweep"] = sweep
    if sweep.get("timed_out"):
        result["events"].append("sweep_timeout")

    sweep_ok = sweep.get("returncode") == 0 and not sweep.get("timed_out")
    active_work_dir = work_dir

    if not sweep_ok and os.environ.get("NVIDIA_NIM_API_KEY", "").strip():
        result["events"].append("self_heal_started")
        heal = nim_patch_script(
            sweep_path.read_text(encoding="utf-8", errors="replace"),
            sweep,
        )
        result["self_heal"] = {k: v for k, v in heal.items() if k != "code"}
        if heal.get("ok") and heal.get("code"):
            # Anti-cheating lock: the embedded spec and verifier must be untouched
            # both before the patched script runs and after it finishes.
            pre = verify_hashes(job_dir, manifest, only={"spec.json", "verify_assertions.py"})
            result["post_heal_hash_check"] = pre
            if not all(v.get("ok") for v in pre.values()):
                result["events"].append("integrity_violation_after_heal")
                return finalize("integrity_violation")

            scratch_dir = work_dir / "self_heal_scratch"
            scratch_dir.mkdir(parents=True, exist_ok=True)
            scratch_script = scratch_dir / "run_sweep.py"
            scratch_script.write_text(heal["code"], encoding="utf-8", newline="\n")
            heal_work = work_dir / "self_heal_work"
            heal_work.mkdir(parents=True, exist_ok=True)
            healed = run_python_script(scratch_script, ["--spec", spec_path, "--out", heal_work], soft_timeout_sec)
            result["self_heal_sweep"] = healed
            if healed.get("timed_out"):
                result["events"].append("healed_sweep_timeout")

            post = verify_hashes(job_dir, manifest, only={"spec.json", "verify_assertions.py"})
            result["post_heal_run_hash_check"] = post
            if not all(v.get("ok") for v in post.values()):
                result["events"].append("integrity_violation_after_healed_run")
                return finalize("integrity_violation")

            if healed.get("returncode") == 0 and not healed.get("timed_out"):
                active_work_dir = heal_work
                sweep_ok = True
                result["events"].append("self_heal_succeeded")

    if sweep_ok:
        # Preliminary RESULTS.json so verify_assertions.py can read/collect it.
        write_json(results_path, dict(result, status="pending_verification"))
        verification = run_python_script(
            verify_path,
            ["--spec", spec_path, "--work-dir", active_work_dir, "--results", results_path],
            soft_timeout_sec,
        )
        result["verification"] = verification
        if verification.get("timed_out"):
            result["events"].append("verification_timeout")
        try:
            written = json.loads(results_path.read_text(encoding="utf-8"))
            if isinstance(written, dict):
                result["verify_output"] = written
        except Exception:
            pass
        if verification.get("returncode") == 0 and not verification.get("timed_out"):
            return finalize("passed")
        return finalize("verification_failed")

    if sweep.get("timed_out") or result.get("self_heal_sweep", {}).get("timed_out"):
        return finalize("timeout")
    if result.get("self_heal", {}).get("attempted"):
        return finalize("self_heal_failed")
    return finalize("sweep_failed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run queued quant jobs from a git round-trip checkout.")
    parser.add_argument("--job-id", default=None, help="Run a single job id (default: all pending jobs).")
    parser.add_argument("--root", default=None, help="Repository root (default: cwd or QUANT_JOB_ROOT).")
    parser.add_argument("--soft-timeout", type=float, default=DEFAULT_SOFT_TIMEOUT_SEC,
                        help="Soft timeout in seconds per subprocess (default: 330 minutes).")
    args = parser.parse_args(argv)

    root = Path(args.root or os.environ.get("QUANT_JOB_ROOT") or Path.cwd()).resolve()
    if args.job_id:
        if not JOB_ID_RE.match(args.job_id):
            parser.error("invalid --job-id (must match ^[A-Za-z0-9._-]+$)")
        jobs = [args.job_id]
    else:
        jobs = discover_jobs(root)

    exit_code = 0
    for job_id in jobs:
        if (root / "jobs" / "completed" / job_id / "RESULTS.json").exists():
            print("[skip] " + job_id + ": RESULTS.json already exists")
            continue
        outcome = run_one_job(job_id, root=root, soft_timeout_sec=args.soft_timeout)
        print("[" + str(outcome["status"]) + "] " + job_id)
        if outcome["status"] != "passed":
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
