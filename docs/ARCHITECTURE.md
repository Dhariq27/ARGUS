# Architecture notes

## Request flow: "Run analysis"

1. `POST /api/analyze {source}`. The analysis runs in `backend/app/services/analysis.py` and is guarded by a lock, so
   only one run happens at a time.
2. Investigator decisions on existing cases (status, assignee, closure) are captured first.
3. `load_into_db`: validate → replace the source tables → clear the analysis tables. Audit logs are kept.
4. `read_tables` → `ml.pipeline.run_pipeline`. The pipeline is pure and takes DataFrames in.
5. `ml.evaluation.evaluate` runs if ground truth is loaded.
6. `_persist` writes provider scores, claim flags, networks, cases, evidence and timelines, then re-applies the
   investigator decisions captured in step 2. New cases get a `CASE_OPENED` audit entry.
7. Funnel, aggregates and evaluation are stored in `analysis_runs.summary`. The dashboard and analytics read from it.

## Pipeline stages (`ml/pipeline.py`)

| Stage | Module | Output |
|---|---|---|
| Context | `features/context.py` | typed, enriched claims (catalog cost/time, service location coordinates), data completeness |
| Rules | `rules/engine.py` | `RuleHit`s per provider, claim flags with amount at risk, rule risk, historical risk |
| Graph | `graph/network.py` | entity graph, strong-tie graph, candidate networks with risk and signals, provider graph features |
| Features + ML | `features/provider_features.py`, `anomaly/isolation.py` | 17 features, Isolation Forest ML risk + drivers |
| Forecast | `prediction/future_risk.py`, `prediction/lstm.py` | 30/60/90-day risk per provider, CV metrics, feature importance |
| Scoring | `scoring/risk.py` | final risk, evidence strength, severity, recommendation, priority |
| Cases | `pipeline._build_cases` | provider and network cases, evidence items, timelines, weekly recommendation |

Graph runs **before** the Isolation Forest because two of the 17 ML features (network degree, network risk) are graph
outputs.

## Why these design choices

- **Rules first, ML second.** Rules are explainable and auditable, so they carry the largest weight and set a floor.
  ML and graph raise or lower confidence; they never act alone.
- **Evidence strength is separate from risk.** A high score from a single method is a reason to look, not to act. The
  recommendation depends on both.
- **Exposure counts each claim once.** Each claim takes its largest amount at risk across rules, so the dollar figure
  doesn't double count.
- **LLM is presentation-only.** It receives the structured evidence package, its output is validated, and it has a
  deterministic fallback.
- **NumPy LSTM.** It avoids a multi-GB deep-learning dependency for a ~1.5K-parameter model. Its gradients are verified
  by finite differences.

## Graph view construction (`backend/app/services/network_view.py`)

A case view includes:
- the case providers;
- their strongest referral neighbours (≥ 3 referrals);
- facilities, ownership groups, locations and investigations;
- up to 18 members, prioritising those shared across case providers;
- up to 10 highest-exposure flagged claims as Claim nodes.

Every node carries its risk, details and relationships, so the click-through panel needs no extra API calls.
