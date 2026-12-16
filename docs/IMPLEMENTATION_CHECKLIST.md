# ClaimShield Nexus — Implementation Checklist

Status legend: [x] done · [~] partial / see note · [ ] not started

## Phase 1 — Environment & structure
- [x] Inspect workspace, toolchain (Python 3.13, Node 22, PostgreSQL 16)
- [x] Monorepo layout: `frontend/`, `backend/`, `ml/`, `data/`, `models/`, `tests/`, `docs/`
- [x] Record environment constraints (see "Build environment notes" below)

## Phase 2 — Synthetic data generator (`ml/generation`)
- [x] Shared reference catalog: synthetic procedure codes, specialties, bundles, places of service
- [x] Locations (fictional, km-grid coordinates), facilities, providers, members
- [x] Normal behaviour: referral-driven ordered services, PCP visits, self-referred care
- [x] Injected scenarios with ground truth (provider- and claim-level)
- [x] Demo ring: P0101 → P0102 → P0103, facilities F010/F011, members M00001–M00050
- [x] Secondary DME ring, individual suspicious providers, borderline "hard negatives"
- [x] Historical investigations (incl. an unsubstantiated one, to illustrate bias)
- [x] CSV export + dataset statistics

## Phase 3 — Database (`backend/app/database`, `backend/app/models`)
- [x] SQLAlchemy models for all 11 spec tables + supporting tables (provider_scores, claim_flags, networks, analysis_runs, ground_truth)
- [x] PostgreSQL (primary) with SQLite fallback for tests
- [x] CSV validation (required columns, types, missing values, duplicates)
- [x] Bulk loader

## Phase 4 — Rule engine (`ml/rules`)
- [x] 9 rules, each returning triggered / score / evidence / source ids / explanation
- [x] Configurable weights, normalised 0–100

## Phase 5 — ML anomaly (`ml/anomaly`)
- [x] Provider feature table (17 spec features)
- [x] Isolation Forest → "ML Anomaly Risk" 0–100, with per-feature deviation explanations

## Phase 6 — Graph analytics (`ml/graph`)
- [x] NetworkX graph: Provider, Member, Claim(aggregated), Facility, Location, Investigation
- [x] Degree, suspicious neighbours, shared facilities/ownership, components, communities, density
- [x] Network risk 0–100, suspicious network detection

## Phase 7 — Risk engine (`ml/scoring`)
- [x] 40/25/20/15 fusion (rules/ML/graph/history), configurable
- [x] Evidence strength HIGH/MEDIUM/LOW + confidence, recommendation logic (no auto-escalation on weak evidence)

## Phase 8 — Future risk (`ml/prediction`)
- [x] Rolling-cutoff training set (no look-ahead)
- [x] Hybrid: NumPy LSTM over weekly billing sequences + gradient-boosted trees (XGBoost if available, else scikit-learn HistGradientBoosting)
- [x] 30/60/90-day "predicted repeat/escalation risk"

## Phase 9 — SIU prioritisation
- [x] Priority score from risk, exposure, member impact, severity, evidence strength, future risk
- [x] Capacity-aware "recommended this week" set

## Phase 10 — API (`backend/app/api`)
- [x] All 17 spec endpoints, validation, friendly errors

## Phase 11–17 — Frontend
- [x] Dashboard · Data Upload · SIU Queue · Investigation Workbench · Network Explorer · Analytics
- [x] Brief generation (LLM + deterministic fallback), investigator actions, audit log

## Phase 18–20
- [x] pytest suite · docker-compose · README · demo walkthrough

## Verification performed
- [x] 33 pytest tests (generator, 9 rules on hand-built data, scoring, full pipeline, LSTM gradient check, API on SQLite, validation)
- [x] Full analysis against PostgreSQL 16 (32,540 claims, ~25 s end to end)
- [x] Frontend type-checked (tsc, strict) against real React 19 / React Router 6.28 / Recharts 3 / Cytoscape types
- [x] Frontend bundled and driven in headless Chromium through the entire demo story (13 screenshots, no runtime errors)
- [ ] `docker compose up --build` (not possible in the build sandbox - see below)

## Build environment notes
The build sandbox can reach GitHub but not PyPI, npm or Docker Hub, and has no
Docker daemon. Consequences:
- Python dependencies were vendored from GitHub source for local testing. The
  Docker image installs them normally from `requirements.txt`.
- The React frontend was type-checked and bundled with the TypeScript, esbuild and Tailwind
  packages available locally (React Router / Recharts compiled from GitHub source), then tested
  in headless Chromium. The project itself uses the standard Vite toolchain (`npm install`).
- `docker compose up --build` is written but could not be executed here.
