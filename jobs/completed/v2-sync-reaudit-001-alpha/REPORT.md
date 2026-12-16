# Quant job report: v2-sync-reaudit-001-alpha

- Status: passed
- Started: 2026-12-16T10:21:43Z
- Finished: 2026-12-16T10:30:41Z
- Root: /home/runner/work/ts-rdp/ts-rdp

## hash_check
```json
{
  "spec.json": {
    "ok": true,
    "expected": "2d5847d6b4b497d7bad5a34e39aa444d9ec7a190e8ae47ee292c853ac08ee610",
    "actual": "2d5847d6b4b497d7bad5a34e39aa444d9ec7a190e8ae47ee292c853ac08ee610"
  },
  "run_sweep.py": {
    "ok": true,
    "expected": "2925ff210f93172ad482076b72f793b3d5466dcbd5d66dd2b7e28566cab5bd80",
    "actual": "2925ff210f93172ad482076b72f793b3d5466dcbd5d66dd2b7e28566cab5bd80"
  },
  "verify_assertions.py": {
    "ok": true,
    "expected": "6b001b369fbf08a5f512175b426e9848f77de1979cb8fda3e4b3cece3799d150",
    "actual": "6b001b369fbf08a5f512175b426e9848f77de1979cb8fda3e4b3cece3799d150"
  }
}
```

## sweep
```json
{
  "cmd": [
    "/opt/hostedtoolcache/Python/3.12.16/x64/bin/python",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/v2-sync-reaudit-001-alpha/run_sweep.py",
    "--spec",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/v2-sync-reaudit-001-alpha/spec.json",
    "--out",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/work/v2-sync-reaudit-001-alpha"
  ],
  "returncode": 0,
  "timed_out": false,
  "stdout": "{\"errors\": [], \"parity\": true}\n",
  "stderr": "",
  "started_at_utc": "2026-12-16T10:21:43Z",
  "finished_at_utc": "2026-12-16T10:30:40Z"
}
```

## verification
```json
{
  "cmd": [
    "/opt/hostedtoolcache/Python/3.12.16/x64/bin/python",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/v2-sync-reaudit-001-alpha/verify_assertions.py",
    "--spec",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/queued/v2-sync-reaudit-001-alpha/spec.json",
    "--work-dir",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/work/v2-sync-reaudit-001-alpha",
    "--results",
    "/home/runner/work/ts-rdp/ts-rdp/jobs/completed/v2-sync-reaudit-001-alpha/RESULTS.json"
  ],
  "returncode": 0,
  "timed_out": false,
  "stdout": "ASSERTIONS OK\n",
  "stderr": "",
  "started_at_utc": "2026-12-16T10:30:40Z",
  "finished_at_utc": "2026-12-16T10:30:41Z"
}
```

## verify_output
```json
{
  "assertions": {
    "spec_sha256_echoed": true,
    "script_is_dispatched_version": true,
    "parity_all_pass": true,
    "truncation_test": true,
    "no_feature_timestamp_after_T": true,
    "no_errors": true,
    "all_experiments_present": true,
    "placebo_ci_contains_zero": true,
    "full_sample": true,
    "compact": true
  },
  "audit": {
    "script_sha256": "2925ff210f93172ad482076b72f793b3d5466dcbd5d66dd2b7e28566cab5bd80",
    "errors": {},
    "job_id": "v2-sync-reaudit-001-alpha",
    "spec_sha256": "2d5847d6b4b497d7bad5a34e39aa444d9ec7a190e8ae47ee292c853ac08ee610",
    "fleet": "alpha",
    "experiments": "E1 E2 E3 E5 E6",
    "smoke": null,
    "calendar_events": 445,
    "conventions": [
      "bp net of fees; n_sync counts every sync bar and unfilled legs earn 0 (spec.stats)",
      "CIs: 10000-draw UTC-day cluster bootstrap; K1 and K6 use the one-sided lower 95% (alpha_one_sided 0.05)",
      "F1 is evaluated only on F0-filled legs (spec.data.aggTrades_scope), $10k per leg",
      "Holm inputs use F1: oos_a+oos_b for E2/E3/E5/E6 (paired delta) and E7; sealed_x for E8",
      "24 h after each split boundary is embargoed; expanding medians use strictly earlier events",
      "unscheduled 2020 FOMC actions are never used"
    ],
    "results": {
      "parity": {
        "pass": true,
        "rows": [
          "sync_2020|83|83|PASS",
          "sync_2021|118|118|PASS",
          "sync_2022|84|84|PASS",
          "sync_2023|57|57|PASS",
          "sync_2024|49|49|PASS",
          "sync_2025|47|47|PASS",
          "sync_2026|27|27|PASS",
          "solo_2020|229|229|PASS",
          "solo_2021|290|290|PASS",
          "solo_2022|164|164|PASS",
          "solo_2023|110|110|PASS",
          "solo_2024|80|80|PASS",
          "solo_2025|60|60|PASS",
          "solo_2026|39|39|PASS",
          "sync_2022_F0_filled_events|57|57|PASS",
          "sync_2022_F0_mean_net_bp|-15.9+-0.5|-15.924|PASS",
          "macro_2022_0830ET_sync_events|6|6|PASS"
        ]
      },
      "truncation_test": {
        "events": 40,
        "max_abs_z_diff": 9.6e-12,
        "pass": true
      },
      "E1": {
        "kill_cols": "fill|split|K1_lo95|K2_mean|K3_ex_top5|K4_pos_years|K5_fill_overstatement|K6_sync_minus_solo_lo95|tripped",
        "kill_checks": [
          "F1|oos_a|26.0|43.6|32.1|6|0.013|-3.2|K6",
          "F1|oos_ab|27.6|42.9|33.3|6|0.013|7.1|none",
          "F0|oos_a|27.3|44.9|33.4|6|0.013|-3.2|K6",
          "F0|oos_ab|28.5|43.9|34.3|6|0.013|7.1|none"
        ],
        "f0_filled_legs_with_F1": 742,
        "sync_minus_solo_F0": [
          "oos_a|221|20.8|-7.9|49.7|-3.2|0.0767",
          "oos_ab|300|27.8|2.9|53.2|7.1|0.0160"
        ],
        "verdict_rule": "F1 fills on oos_a; K4 over all years; K5 over all legs",
        "killed_by": [],
        "demoted_by_K6": true
      },
      "E2": {
        "oos_ab_delta": "F1|300|-0.6|-1.6|0.0|-1.4|0.9105",
        "rejected_mean_bp": "31.3",
        "rejected_mean_below_zero": false,
```