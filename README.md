# ARGUS — Healthcare Fraud Intelligence

*(formerly ClaimShield Nexus; folder names, package names and internal identifiers keep the original name)*

**FWA intelligence for Special Investigations Units — from thousands of unexplained alerts to a short, ranked list of evidence-backed cases.**

> All data in this project is **synthetic**. No real patients, members, providers, facilities or places are represented.
> Risk scores indicate elevated fraud, waste and abuse (FWA) risk that requires human review — they are never a fraud determination.

Team Apex · Acentra hackathon · Problem: *ClaimShield Nexus (Hard)*

---

## 1. Problem

Healthcare payers process millions of claims across professional, facility, pharmacy, lab, ambulance, behavioural health,
home health and DME services. Most are legitimate. FWA is usually invisible in a single claim; it shows up only when
claims are connected to provider behaviour, referrals, ownership, timing, locations and investigation history. SIU teams
are flooded with alerts they cannot explain or prioritise.

## 2. Solution

ARGUS is an end-to-end investigation platform:

| Step | What happens |
|---|---|
| **Load** | Upload CSVs (claims, providers, members, facilities, referrals, relationships, investigations, locations) or load the synthetic demo dataset. Every table is validated (schema, types, missing values, duplicates, referential integrity). |
| **Detect** | Three complementary methods: **9 deterministic rules**, an **Isolation Forest** anomaly model, and **NetworkX graph analytics** that find coordinated provider networks. |
| **Score** | Final risk = 40% rules + 25% ML + 20% graph + 15% history (configurable), with an **evidence-strength** level (HIGH / MEDIUM / LOW) based on independent signals, cross-method agreement and data completeness. |
| **Predict** | **30/60/90-day repeat/escalation risk** from a hybrid **LSTM + XGBoost** model trained on point-in-time features. |
| **Prioritise** | An SIU queue ranked by risk, potential exposure, member impact, severity, evidence strength and future risk, with a capacity-aware "recommended this week" set. |
| **Explain** | Every case has evidence items with source tables, fields and record IDs (drill down to the actual claim rows), a data-derived timeline, an interactive network graph, and an investigation brief (LLM or deterministic template). |
| **Decide** | Investigators assign, annotate, review, monitor, escalate or close cases. Every action is written to an audit log. Weak-evidence cases cannot be escalated without a written justification. |

### Results on the synthetic benchmark (computed by the app, not hard-coded)

| Measure | Value |
|---|---|
| Claims analysed → rule alerts → cases → recommended this week | 32,540 → 10,003 → 39 → 10 (99.6% fewer items than alerts) |
| Top-of-queue precision (recommended this week) | 10 / 10 are injected suspicious entities |
| Provider-level: case generated | precision 0.89, recall 0.92, F1 0.90 |
| Provider-level: actionable case (MEDIUM/HIGH evidence) | precision 1.00, recall 0.67 |
| ROC-AUC: final risk / rules only / ML only | 0.998 / 0.995 / 0.940 |
| Injected networks recovered | 2 of 2 (exact provider sets) |
| Borderline "hard negatives" escalated | 0 of 14 |
| Future-risk ROC-AUC (30 / 60 / 90 days, provider-grouped CV) | 0.98 / 0.95 / 0.95 |

These measure how well the pipeline recovers behaviour the generator injected. They do **not** predict performance on real claims.

---

## 3. Architecture

```
            ┌──────────────── React + TypeScript (Vite, Tailwind, Recharts, Cytoscape.js) ───────────────┐
            │ Dashboard · Data upload · SIU queue · Investigation workbench · Network explorer · Analytics │
            └──────────────────────────────────────────┬──────────────────────────────────────────────────┘
                                                       │ REST /api
            ┌──────────────────────────────────────────▼──────────────────────────────────────────────────┐
            │ FastAPI  (validation · analysis runner · cases · evidence · briefs · decisions · audit)      │
            └───────┬─────────────────────────────────────────────────────────────┬───────────────────────┘
                    │ SQLAlchemy                                                  │ pure-Python pipeline
            ┌───────▼─────────┐     ┌─────────────────────────────────────────────▼───────────────────────┐
            │  PostgreSQL     │     │ ml/  context → rules → graph → features + Isolation Forest →          │
            │  source tables  │◄────┤      risk fusion + evidence strength → LSTM+XGBoost forecast →        │
            │  analysis tables│     │      cases, evidence, timelines, SIU priority → evaluation           │
            └─────────────────┘     └──────────────────────────────────────────────────────────────────────┘
                                         optional: LLM API for brief narrative (template fallback)
```

Pipeline order and data flow are documented in `ml/pipeline.py`; full details in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### Repository layout

```
claimshield-nexus/
├── frontend/            React app (src/pages, components, layouts, services, hooks, types, utils)
├── backend/app/         FastAPI: api/, models/ (SQLAlchemy), schemas/ (Pydantic), services/, database/, core/
├── ml/
│   ├── catalog.py       synthetic procedure codes, specialties, bundles (shared by generator and rules)
│   ├── generation/      synthetic data generator + statistics
│   ├── features/        analysis context and provider features
│   ├── rules/           9-rule engine
│   ├── anomaly/         Isolation Forest
│   ├── graph/           NetworkX entity graph, strong-tie graph, network detection
│   ├── prediction/      NumPy LSTM + gradient-boosted trees (30/60/90-day)
│   ├── scoring/         fusion, evidence strength, recommendations, priority
│   ├── evaluation/      metrics against ground truth
│   └── pipeline.py      orchestration
├── data/synthetic/      generated demo dataset (+ ground truth used only for evaluation)
├── investigator/        Investigator PWA (separate React app; see "Investigator PWA" below)
├── tests/               pytest suite (39 tests)
├── docs/                architecture notes and implementation checklist
└── docker-compose.yml
```

## 4. Technology stack

- **Frontend:** React 19, TypeScript, Vite 6, Tailwind CSS 4, Recharts 3, React Router 6, Lucide icons, Cytoscape.js
- **Backend:** Python 3.12+, FastAPI, Pydantic 2, SQLAlchemy 2, psycopg 3
- **Database:** PostgreSQL 16 (SQLite is used automatically by the tests)
- **ML / analytics:** pandas, NumPy, scikit-learn (Isolation Forest), XGBoost, NetworkX, a NumPy LSTM
- **AI:** pluggable LLM (Anthropic or any OpenAI-compatible API) for brief narrative only; deterministic fallback
- **DevOps:** Docker, docker compose; pytest; vitest

## 5. Database schema

Source tables (mirroring the CSVs): `claims`, `providers`, `members`, `facilities`, `referrals`, `relationships`,
`investigations`, plus `locations` (fictional km-grid coordinates for travel checks).

Analysis tables (rebuilt each run): `cases`, `evidence`, `case_timeline`, `provider_scores`, `claim_flags`, `networks`,
`investigation_briefs`, `analysis_runs` (funnel, aggregates, evaluation).

Append-only: `audit_logs`. Evaluation only: `ground_truth_providers`, `ground_truth_claims`.

All columns required by the brief are present; see `backend/app/models/tables.py`.

## 6. Synthetic data

`python -m ml.generation` creates ~32.5K claims, 500 providers, 5,000 members, 100 facilities, 50 locations, ~8,000
referrals, ~3,600 relationship records and 24 historical investigations (all sizes configurable).

**Normal behaviour:** referral-driven care (PCPs, orthopedics, cardiology, ER order labs, imaging, PT, DME, home health),
self-referred care, realistic noise (denied-then-resubmitted claims, a few benign duplicates, busy-but-legitimate
practices, normal clinic ownership).

**Injected scenarios (with ground truth):**
- **Demo ring `NET-DEMO-01`:** P0101 (family practice, owns F010 and F011) sends >80% of referrals to P0102
  (orthopedics at F010, ~8× peer volume, duplicates, upcoding, high-value MRI and arthroscopy), which refers everything
  to P0103 (PT at F011, ~5× volume, >10 billed hours per day). Recruited members M00001–M00050 live far away. Billing
  ramps up sharply in the last quarter. Prior investigations exist on P0102 and P0103.
- **DME ring `NET-DEMO-02`:** P0201 → P0202/P0203 (common ownership of F020), unsupported DME and home-health claims,
  some for members billed before their enrollment date.
- **Individual providers:** duplicate billing, upcoding, unbundling, phantom services, impossible timing, excessive
  utilisation, rapid growth; about half have prior investigations.
- **Borderline "hard negatives" (label 0):** slightly high volume, slightly high-complexity coding, or a prior
  investigation that found nothing. These test that the system expresses uncertainty instead of escalating.

Procedure codes are synthetic (e.g. `EM103`, `LB200`, `IMG303`); they deliberately avoid real CPT numbering.

## 7. Detection methods

### Rule engine (`ml/rules/engine.py`)
Each rule returns, per provider: triggered flag, 0–1 score, explanation, metrics, source table, source record IDs and
first-signal date. It also emits claim-level flags with a dollar *amount at risk*.

| Rule | Logic (abridged) | Default weight |
|---|---|---|
| Duplicate billing | same member, provider, procedure and date, amount within 2%; denied originals ignored | 25 |
| Excessive utilisation | volume or units-per-member ≥ 2.5× specialty median | 20 |
| Upcoding | share of level 4–5 visits vs specialty peers (gap ≥ 22 pts, binomial z ≥ 3) | 20 |
| Unbundling | ≥ 2 components of a panel billed without the panel code, same member and date | 20 |
| Phantom services | ordered services with no matching referral/order, or dated before member enrollment ("insufficient supporting evidence") | 30 |
| Impossible timing | > 10 billed provider-hours per day; same member in-person > 250 km apart on one day | 30 |
| Referral concentration | ≥ 60% of ≥ 20 outbound referrals to one provider (and inbound dependence) | 15 |
| Shared ownership | material referral flow between entities linked by ownership | 20 |
| Previous investigation | outcome-weighted, 2-year half-life; feeds the **historical** component | 25 |

Rule risk = `100 × (1 − e^(−points/45))`: diminishing returns, so several independent rules are needed to reach high
risk. Weights and thresholds live in `RuleConfig`.

### ML anomaly (`ml/anomaly/isolation.py`)
Isolation Forest over 17 peer-relative provider features (claim volume, amounts, members, procedure mix, high-cost
share, duplicate ratio, referrals and concentration, facilities, locations, 30/60/90-day billing growth, prior
investigation, network degree and risk). Normalised so the median provider is 0 and the 99th percentile is 100.
Each provider's top deviating features are shown as drivers. Labelled **"ML Anomaly Risk"**.

### Graph analytics (`ml/graph/network.py`)
- **Entity graph:** Provider, Member, Facility, Location, OwnershipGroup and Investigation nodes; TREATED, REFERRED_TO,
  WORKS_AT, OWNS, LOCATED_AT and INVESTIGATED edges. Claim nodes are added for flagged claims in case views.
- **Strong-tie graph:** providers linked only by material ties (concentrated referral flows, ownership carrying
  referrals, heavily shared member panels). Connected groups, split with Louvain when large, become candidate
  networks.
- **Scoring:** network risk combines member rule risk, the share of suspicious members and structural signals.
  Per-provider graph risk adds suspicious neighbours and ownership ties.

## 8. Risk scoring, evidence strength and prioritisation (`ml/scoring/risk.py`)

- **Final risk** = 0.40 rules + 0.25 ML + 0.20 graph + 0.15 historical, floored at 80% of the rule score. Without the
  floor, a strong deterministic finding would be diluted for a provider with no network or history. Network cases
  combine member signals with a noisy-OR.
- **Evidence strength:** points for strong and weak rule signals, ML agreement, graph evidence and history. HIGH requires
  ≥ 3 points from ≥ 2 independent methods. One level is removed for incomplete data or low claim volume.
- **Recommendation (uncertainty-aware):**
  - LOW evidence → *Monitor / request additional evidence*, whatever the score.
  - MEDIUM evidence → *Request records / targeted review*.
  - HIGH evidence with risk ≥ 70 → *Prioritize for SIU review*.
- **Priority (0–100):** 30% risk, 20% exposure (log-scaled), 10% member impact, 10% severity, 15% evidence strength,
  15% 90-day risk. The top cases with MEDIUM/HIGH evidence, up to `SIU_WEEKLY_CASE_CAPACITY`, are marked *recommended
  this week*.
- **Potential exposure** counts each flagged claim once, using the portion plausibly at risk under the triggering rule.

## 9. Future risk prediction (`ml/prediction/`)

- **Target:** recurrence or escalation of *claim-level rule-flagged activity* in the next 30, 60 or 90 days (≥ 3/4/5
  flagged claims, or ≥ 1.5× flagged dollars vs the previous window). It is "predicted repeat/escalation risk", **not**
  a probability of fraud.
- **Training data:** monthly cutoffs inside the data window; features use only data up to the cutoff.
- **Model:** a NumPy LSTM (16 weekly steps × 4 signals, gradient-checked in `tests/test_lstm.py`) produces a
  per-horizon score. That score is used out-of-fold as a feature for XGBoost alongside 14 tabular point-in-time
  features. XGBoost falls back to scikit-learn HistGradientBoosting if it isn't installed.
- **Evaluation:** provider-grouped cross-validation, with ablations (trees only, LSTM only) shown in Analytics.

## 10. Explainable AI and the investigation brief

- Every evidence item records: method, explanation, source table, data fields, source record IDs and metrics. The
  workbench loads the **actual source rows** (e.g. the duplicate claim pairs) on demand.
- Timelines are built from data: ownership start dates, prior investigations, first referral of a concentrated flow,
  first signal per rule, the month volume crossed 2× peers, the threshold-crossing claim, and case generation.
- **Brief:** the LLM receives only a structured evidence package. It must cite evidence IDs and must not claim fraud
  is proven. Output is validated (all 8 sections, no determinative language); anything invalid falls back to the
  deterministic template. **Risk is never computed by the LLM.**

## 11. Responsible AI

- Synthetic data only; demo data is labelled throughout the UI.
- Non-accusatory language everywhere ("elevated FWA risk", "insufficient supporting evidence", "requires review").
- Human in the loop: the system recommends; investigators decide. Every view, note, status change and decision is
  audited, and decisions survive re-analysis.
- **Fail-safe defaults:**
  - Low-evidence cases are routed to monitoring, and escalating them requires a written justification (enforced by
    the API).
  - Prediction failures fall back to a transparent heuristic.
  - LLM failures fall back to the template.
- **Bias awareness:** prior-investigation weight decays over time and is only 15% of the score. Borderline providers
  with prior "no issue" investigations are part of the benchmark. Peer comparisons are within specialty.
- A visible *AI safety and limitations* panel sits on every case.

## 12. Running the project

### Option A — Docker (recommended)

```bash
cp .env.example .env          # optional: add LLM_API_KEY
docker compose up --build
```

- Frontend: http://localhost:3000
- API: http://localhost:8000/api/health (OpenAPI docs at http://localhost:8000/docs)

With `AUTO_LOAD_DEMO=true` (the default in compose), the demo analysis runs automatically on first start (~30
seconds). Otherwise, click **Load demo dataset** on the dashboard.

### Option B — Local

Prerequisites: Python 3.12+, Node 20+, PostgreSQL 16.

```bash
# 1. database
createuser -s claimshield; createdb -O claimshield claimshield   # or use any Postgres + DATABASE_URL
cp .env.example .env

# 2. backend
pip install -r backend/requirements.txt
python -m ml.generation                      # (optional) regenerate synthetic data
cd backend && uvicorn app.main:app --reload --port 8000

# 3. frontend (new terminal)
cd frontend && npm install && npm run dev    # http://localhost:5173 (proxies /api to :8000)
```

### Investigator PWA (separate app)

The investigator workspace is its own installable Progressive Web App in `investigator/`. It is not part of the admin
app. Both apps use the same backend and database, and the admin's **Assign / Reassign investigator** action is what
connects them.

```
Admin web app (frontend/)  ──/api/* (unchanged)──────────►  FastAPI  ◄──/api/investigator/* (signed-in, scoped)──  Investigator PWA (investigator/)
                                                              │
                                              shared database (cases.assigned_to, status, audit_logs,
                                              + investigators, evidence_reviews, case_findings)
```

- **Sign in:** the seeded demo accounts are `dana.whitfield`, `marcus.brennan`, `priya.natarajan`, `elena.morales`,
  `samuel.okafor` and `ingrid.lindqvist`. They use the password set by `INVESTIGATOR_DEMO_PASSWORD` (see
  `.env.example`). Names match the admin dropdown.
- **Scoping:** an investigator sees and acts on a case only while the admin has it assigned to them. Reassigning a case
  removes access immediately.
- **Workspace:**
  - My cases: New badges, "Start here", sorting, and a toast when a new case is assigned.
  - Case tabs: overview with risk breakdown and data sources, evidence checklist (confirm, dispute or needs records),
    flagged claims with member context, provider history and prior investigations, network graph, timeline, AI brief,
    and findings & activity.
  - Suggested next steps derived from the case state.
- **Actions:** add note, mark under review, monitor, escalate (the LOW-evidence justification rule still applies), and
  record outcome & close. Assignment stays with the admin. Actions go through the same decision logic as before, so the
  admin's SIU queue and workbench show the new status.
- **PWA and data safety:**
  - The service worker caches only the app shell (HTML, JS/CSS, icons, fonts).
  - `/api` is never cached, and investigator API responses send `Cache-Control: no-store`.
  - Offline, the app opens and shows what is already in memory, and actions pause until the connection returns.
  - The service worker registers only in production builds (`npm run build && npm run preview`, port 4174).
- **Installing ARGUS (Investigator only):**
  - The header has an **Install app** button, and the sign-in screen has an "Install ARGUS App" link.
  - Chrome and Edge show their native install prompt, only after the click.
  - Other browsers, including iOS Safari, get step-by-step instructions ("Add to Home Screen").
  - The button is hidden when ARGUS is already running as an installed app.
  - When a new version is deployed, installed apps show "A new version of ARGUS is ready. Reload."
  - Installing requires HTTPS, except on `localhost`. The admin app is a normal website with no manifest and no service worker.
- **Run locally:** `cd investigator && npm install && npm run dev` (http://localhost:5174, proxies `/api` to :8000).
  With Docker the app runs at http://localhost:3001.

### Generating synthetic data

```bash
python -m ml.generation --seed 42 --providers 500 --members 5000 --referrals 7500 --out data/synthetic
```

The command prints dataset statistics: row counts, scenario counts, networks and demo-ring volumes.

### Tests

```bash
python -m pytest            # 39 backend tests (generator, rules, scoring, pipeline, LSTM gradients, API, validation, investigator API)
cd frontend && npm test     # frontend unit tests (vitest)
```

No authentication is implemented (prototype). The acting user is `investigator.demo`.

## 13. Demo flow (about 5 minutes)

1. **Dashboard:** the funnel shows 32,540 claims → 10,003 rule alerts → 39 cases → 10 recommended this week, with
   suspicious claims, $1.4M potential exposure, the risk trend and 30/60/90-day risk.
2. **SIU queue:** sorted by priority. Open **CASE-NET-001** (risk 92, Critical, HIGH evidence).
3. **Why flagged:** coordinated network; 57 duplicate claims; 8.7× peer utilisation; 82–100% referral concentration;
   shared ownership (OG31, F010/F011); rapid billing growth; impossible timing; prior investigation. Expand
   *Duplicate billing* → **View source records** shows the actual claim rows.
4. **Risk breakdown:** rules 100, ML 100, graph 91, historical 59 → 92. Forecast: 30/60/90-day risk of 99/100/100.
5. **Timeline:** from P0101's ownership of F010 (Nov 2024), through prior investigations, the start of the referral
   flow and the first duplicates, to the threshold crossing and case generation.
6. **Network tab:** P0101 → P0102 → P0103 referral arrows, F010/F011 owned via OG31, prior investigations and flagged
   claims. Click nodes for details.
7. **Investigation brief:** generate it. All eight sections appear, with evidence IDs, limitations and the recommended
   human action.
8. Add a note, then **Escalate to SIU**. The audit log shows the note, escalation and decision.
9. **Contrast:** filter the queue to LOW evidence, open a case and try to escalate. The system asks for a written
   justification.
10. **Analytics:** model evaluation on the synthetic benchmark, ablations, network recovery.

## 14. Known limitations

- Synthetic data is cleaner than real claims. Real payers have messier coding, out-of-network care and incomplete
  referral data.
- Rule flags are computed over the full window. The forecast's point-in-time features reuse those flags, which
  slightly overstates forecast accuracy. Re-running rules per cutoff would fix this.
- The future-risk target is "continued flagged activity", which is easier to predict than adjudicated fraud outcomes.
- Network detection relies on observable ties. Undisclosed ownership or cash kickbacks are invisible to it.
- Thresholds are tuned for the synthetic distribution and would need calibration on real data.
- The admin app has no authentication or role-based access (single acting user). The Investigator PWA has demo
  sign-in with signed tokens, but there is no password reset or account management yet.
- In the build environment used to create this prototype, Docker images could not be built (no registry access). The
  Docker files follow standard patterns but should be smoke-tested once on a connected machine.

## 15. Future improvements

- Active learning: use investigator closure outcomes as labels for a supervised model.
- Per-cutoff rule recomputation and calibrated (isotonic) forecast probabilities.
- Clinical-necessity rules (diagnosis–procedure compatibility), pharmacy-specific rules (early refills, doctor shopping).
- Geospatial map of members and facilities; member-centric cases (recruited-patient detection).
- Role-based access, case assignment workload balancing, SLA tracking.
- Fairness monitoring of flag rates by specialty and region.
#   A R G U S  
 