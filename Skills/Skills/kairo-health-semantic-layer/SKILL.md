---
name: kairo-health-semantic-layer
description: Query and interpret Kairo HealthKit profiles, baselines, and factors.
---

# Kairo health semantic layer

Read first: `references/semantic-layer.md` (queries/claims), `references/source-inventory.md` (coverage/freshness), `references/evidence.md` (sleep, mood, provenance, factors).

- Prefer `health_daily_profiles` and `health_daily_features`; use `health_current_observations` only for missing features or audits.
- Use effective time for behaviour and receipt time for ingestion reliability.
- Predict self-reported mood from passive signals.
- Compare against owner's trailing baseline before population ranges.
- Never imply causality/diagnosis/certainty from `k`; report target, horizon, lag, sample size, coverage, validation, caveats.
- A missing record proves neither zero activity nor denied permission.
- Keep context bounded and owner-authenticated; no unrestricted SQL/raw dumps. Canonical code: Kairo `docs/`, `web/db/`.
