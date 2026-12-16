"""verify_assertions.py - hard pass/fail gate for v2-sync-reaudit-001-alpha.

Refuses to run unless run_sweep.py is the exact dispatched build, then calls its --verify mode."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

JOB_ID, FLEET = "v2-sync-reaudit-001-alpha", "alpha"
SPEC_SHA256 = "2d5847d6b4b497d7bad5a34e39aa444d9ec7a190e8ae47ee292c853ac08ee610"
SCRIPT_SHA256 = "2925ff210f93172ad482076b72f793b3d5466dcbd5d66dd2b7e28566cab5bd80"


def main() -> int:
    ap = argparse.ArgumentParser()
    for k in ("--spec", "--work-dir", "--results"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    script = Path(__file__).resolve().parent / "run_sweep.py"
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    if sha(script) != SCRIPT_SHA256 or sha(a.spec) != SPEC_SHA256:
        print("ASSERTIONS FAILED: dispatched file hash mismatch")
        return 1
    rc = subprocess.run([sys.executable, str(script), "--verify", "--spec", a.spec, "--work-dir", a.work_dir,
                         "--results", a.results]).returncode
    d = json.loads((Path(a.work_dir) / "audit.json").read_text(encoding="utf-8"))
    bad = [k for k, want in (("job_id", JOB_ID), ("fleet", FLEET), ("script_sha256", SCRIPT_SHA256)) if d.get(k) != want]
    if bad:
        print("BUNDLE CHECK FAILED: " + ", ".join(bad))
    return 1 if rc or bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
