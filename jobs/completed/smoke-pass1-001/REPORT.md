# Quant job report: smoke-pass1-001

- Status: passed
- Started: 2026-12-15T22:06:10Z
- Finished: 2026-12-15T22:06:11Z
- Root: /home/runner/work/ts-rdp/ts-rdp

## hash_check
```json
{
  "spec.json": {
    "ok": true,
    "expected": "bc6449ac6ca1a5128ac9cfade499cfb296bae3b15634f12a82c73e90853eb243",
    "actual": "bc6449ac6ca1a5128ac9cfade499cfb296bae3b15634f12a82c73e90853eb243"
  },
  "run_sweep.py": {
    "ok": true,
    "expected": "29af210176765849d4030d156036a863bac8a6db61ccf25d53c01aac0af0c810",
    "actual": "29af210176765849d4030d156036a863bac8a6db61ccf25d53c01aac0af0c810"
  },
  "verify_assertions.py": {
    "ok": true,
    "expected": "36dc91b7c7396e02a8713ee71c8c6ed1835980314c3ee804b36caad286cd5fd6",
    "actual": "36dc91b7c7396e02a8713ee71c8c6ed1835980314c3ee804b36caad286cd5fd6"
  }
}
```

## sweep
```json
{
  "cmd": [
    "/opt/hostedtoolcache/Python/3.12.16/x64/bin/python",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/smoke-pass1-001/run_sweep.py",
    "--spec",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/smoke-pass1-001/spec.json",
    "--out",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/work/smoke-pass1-001"
  ],
  "returncode": 0,
  "timed_out": false,
  "stdout": "SMOKE SWEEP OK: 499500.0\n",
  "stderr": "",
  "started_at_utc": "2026-12-15T22:06:10Z",
  "finished_at_utc": "2026-12-15T22:06:11Z"
}
```

## verification
```json
{
  "cmd": [
    "/opt/hostedtoolcache/Python/3.12.16/x64/bin/python",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/smoke-pass1-001/verify_assertions.py",
    "--spec",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/smoke-pass1-001/spec.json",
    "--work-dir",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/work/smoke-pass1-001",
    "--results",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/completed/smoke-pass1-001/RESULTS.json"
  ],
  "returncode": 0,
  "timed_out": false,
  "stdout": "SMOKE ASSERTIONS OK\n",
  "stderr": "",
  "started_at_utc": "2026-12-15T22:06:11Z",
  "finished_at_utc": "2026-12-15T22:06:11Z"
}
```

## verify_output
```json
{
  "job_id": "smoke-pass1-001",
  "status": "pending_verification",
  "started_at_utc": "2026-12-15T22:06:10Z",
  "root": "/home/runner/work/ts-rdp/ts-rdp",
  "events": [],
  "hash_check": {
    "spec.json": {
      "ok": true,
      "expected": "bc6449ac6ca1a5128ac9cfade499cfb296bae3b15634f12a82c73e90853eb243",
      "actual": "bc6449ac6ca1a5128ac9cfade499cfb296bae3b15634f12a82c73e90853eb243"
    },
    "run_sweep.py": {
      "ok": true,
      "expected": "29af210176765849d4030d156036a863bac8a6db61ccf25d53c01aac0af0c810",
      "actual": "29af210176765849d4030d156036a863bac8a6db61ccf25d53c01aac0af0c810"
    },
    "verify_assertions.py": {
      "ok": true,
      "expected": "36dc91b7c7396e02a8713ee71c8c6ed1835980314c3ee804b36caad286cd5fd6",
      "actual": "36dc91b7c7396e02a8713ee71c8c6ed1835980314c3ee804b36caad286cd5fd6"
    }
  },
  "work_dir": "/home/runner/work/ts-rdp/ts-rdp/jobs/work/smoke-pass1-001",
  "sweep": {
    "cmd": [
      "/opt/hostedtoolcache/Python/3.12.16/x64/bin/python",
      "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/smoke-pass1-001/run_sweep.py",
      "--spec",
      "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/smoke-pass1-001/spec.json",
      "--out",
      "/home/runner/work/ts-rdp/ts-rdp/jobs/work/smoke-pass1-001"
    ],
    "returncode": 0,
    "timed_out": false,
    "stdout": "SMOKE SWEEP OK: 499500.0\n",
    "stderr": "",
    "started_at_utc": "2026-12-15T22:06:10Z",
    "finished_at_utc": "2026-12-15T22:06:11Z"
  }
}
```