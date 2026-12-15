# Eval pre-registrations

A record here is a hypothesis locked before a run: `<id>.json`, written by
`ck eval --prereg-lock spec.json` and never overwritten. Directory override: `CK_EVAL_PREREG`.

## Spec fields

Required: `id` (`[a-z0-9][a-z0-9._-]*`), `hypothesis`, `primary_metric`, `direction`
(`gte|gt|lte|lt`), `threshold`, `sample_size` (trials per eval), `stop_rule`.
Optional: `secondary_metrics`, `eval_ids`, `models`, `max_total_cost_usd`.
`threshold` and `max_total_cost_usd` must be finite (no NaN or Infinity); `sample_size` is an integer from 1 to 1000.
Metrics: `pass_at_k`, `pass_pow_k`, `pass_rate`, `flaky_fraction`, `mean_duration_s`, `total_cost_usd`.

The record adds `locked_at` (UTC), a per-eval digest of what scores each eval
(fingerprint, checks, cost budget) and a `spec_hash` over all of it.

## Workflow

```bash
ck eval --prereg-lock spec.json                     # then commit the record
ck eval --prereg evals/prereg/<id>.json --trials N --model M --json > report.json
ck eval --prereg-verify report.json
```

## Exit codes

0 ok (`NOT_CONFIRMED` and warnings stay 0); 1 an eval failed; 2 refusal or usage error;
3 integrity flag.

## Flags

| Code | Meaning |
|---|---|
| `RECORD_TAMPERED` | record hash does not match its content |
| `LOCKED_AFTER_RUN` | run started before the record was locked |
| `SAMPLE_SIZE_DEVIATION` | trials differ from `sample_size` |
| `MODEL_NOT_REGISTERED` | a model ran that the spec did not list |
| `MODEL_MISSING` | a model the spec listed did not run |
| `EVAL_MISSING` | a registered eval did not run |
| `STOP_RULE_VIOLATED` | total cost exceeded `max_total_cost_usd` |
| `METRIC_ADDED` / `METRIC_REMOVED` | metric lists changed after the run |
| `SPEC_CHANGED` | a spec field changed after the run |
| `VERDICT_MISMATCH` | embedded verdict does not match the report stats |

Warning only (exit unchanged): `DEFINITIONS_CHANGED <eval id>`. Read it.

## What this does not prove

The hash and timestamp are tamper-evident, not tamper-proof. The clock is self-asserted
and a record can be deleted and re-locked. Commit the record before the run; git history
is the real clock.
