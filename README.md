<p align="center"><h1>ARGUS – Healthcare Fraud Intelligence</h1> </p>

<p align="center">
  <strong>Turning Healthcare Claims into Explainable Fraud, Waste & Abuse Intelligence</strong>
</p>

<p align="center">
  AI-Powered Investigation & Risk Prioritization Platform
</p>

---

## Overview

ARGUS is an AI-powered Healthcare Fraud, Waste and Abuse (FWA) intelligence platform designed to help Special Investigation Units (SIUs) identify suspicious healthcare billing patterns, uncover coordinated provider networks, and prioritize cases for human investigation.

Healthcare fraud is rarely visible in a single claim. Suspicious activities often emerge through relationships between providers, patients, facilities, referrals, billing patterns and historical investigations.

ARGUS addresses this challenge through a multi-layered intelligence pipeline combining deterministic rule-based detection, machine learning anomaly detection, graph analytics and predictive modeling.

The platform transforms thousands of alerts into a prioritized list of explainable, evidence-backed investigation cases.

**Important:** ARGUS uses entirely synthetic healthcare data. Risk scores indicate elevated FWA risk requiring human review and are not determinations of fraud.

## Key Features

### 1. Intelligent FWA Detection
- Nine deterministic rules for identifying suspicious healthcare billing patterns.
- Isolation Forest for detecting unusual provider behavior.
- NetworkX graph analytics for identifying coordinated provider networks.
- Detection of duplicate billing, upcoding, unbundling, phantom services and excessive utilization.

### 2. Explainable Risk Scoring
- Combines rule-based, machine learning, graph and historical risk signals.
- Configurable weighted risk calculation.
- Evidence-strength classification: HIGH, MEDIUM and LOW.
- Identifies the underlying signals supporting each investigation case.

### 3. Predictive Risk Analytics
- Hybrid LSTM and XGBoost architecture.
- Predicts repeat/escalation risk across 30, 60 and 90-day horizons.
- Uses point-in-time features for forecasting.
- Provides model evaluation and comparison analytics.

### 4. SIU Investigation Workbench
- Priority-ranked investigation queue.
- Evidence-backed case management.
- Interactive provider relationship graphs.
- Data-driven investigation timelines.
- Investigation briefs with source-level evidence references.
- Case assignment, monitoring, escalation and closure workflows.

### 5. Investigator Progressive Web App
- Dedicated investigator workspace.
- Assigned case management.
- Evidence review and findings.
- Investigation notes and status updates.
- Installable PWA experience with offline app-shell support.

### 6. Audit & Responsible AI
- Records investigator actions in an audit log.
- Requires written justification when escalating low-evidence cases.
- Human-in-the-loop investigation decisions.
- Non-accusatory risk communication.
- Transparent AI limitations and evidence tracking.

## System Architecture

```text
             React + TypeScript Frontend
                       |
                  REST API
                       |
                 FastAPI Backend
                       |
          +------------+-------------+
          |                          |
     PostgreSQL                ML Pipeline
          |                          |
     Source Tables        +----------+----------+
                          |          |          |
                     Rule Engine  Isolation   Graph
                                  Forest    Analytics
                          |          |          |
                          +----------+----------+
                                     |
                              Risk Fusion
                                     |
                            Evidence Strength
                                     |
                             LSTM + XGBoost
                                     |
                           SIU Case Prioritization
                                     |
                        Investigation & Audit System
```

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, TypeScript, Vite |
| UI | Tailwind CSS, Recharts |
| Visualization | Cytoscape.js |
| Backend | Python, FastAPI |
| Database | PostgreSQL, SQLAlchemy |
| Data Processing | Pandas, NumPy |
| Machine Learning | Scikit-learn, Isolation Forest, XGBoost |
| Deep Learning | NumPy-based LSTM |
| Graph Analytics | NetworkX |
| Testing | Pytest, Vitest |
| DevOps | Docker, Docker Compose |

## Risk Scoring Methodology

ARGUS combines multiple independent detection signals into a unified risk score.

```text
Final Risk Score =

40% Rule-Based Risk
25% ML Anomaly Risk
20% Graph Risk
15% Historical Risk
```

Evidence strength is evaluated separately using independent signals, cross-method agreement and data completeness.

The system prioritizes cases using:

- Risk severity
- Potential financial exposure
- Member impact
- Evidence strength
- Predicted future risk

Low-evidence cases are recommended for monitoring or additional investigation rather than automatic escalation.

## Benchmark Results

The following results were measured on the project's synthetic benchmark dataset.

| Metric | Result |
|---|---:|
| Claims analyzed | 32,540 |
| Rule alerts generated | 10,003 |
| Investigation cases | 39 |
| Recommended cases | 10 |
| Top-of-queue precision | 10/10 |
| Provider-level F1 Score | 0.90 |
| Final Risk ROC-AUC | 0.998 |
| Injected Networks Recovered | 2/2 |
| 30-Day Future-Risk ROC-AUC | 0.98 |
| 60-Day Future-Risk ROC-AUC | 0.95 |
| 90-Day Future-Risk ROC-AUC | 0.95 |

**Evaluation note:** These metrics measure recovery of patterns deliberately injected into synthetic data. They do not establish performance on real-world healthcare claims or prove actual fraud detection effectiveness.

## Project Structure

```text
ARGUS/
│
├── frontend/              # React application
│   ├── src/
│   │   ├── pages/
│   │   ├── components/
│   │   ├── layouts/
│   │   ├── services/
│   │   ├── hooks/
│   │   └── utils/
│
├── backend/
│   └── app/
│       ├── api/
│       ├── models/
│       ├── schemas/
│       ├── services/
│       ├── database/
│       └── core/
│
├── ml/
│   ├── generation/
│   ├── features/
│   ├── rules/
│   ├── anomaly/
│   ├── graph/
│   ├── prediction/
│   ├── scoring/
│   ├── evaluation/
│   └── pipeline.py
│
├── investigator/          # Investigator PWA
├── data/
│   └── synthetic/
├── docs/
├── tests/
├── docker-compose.yml
└── README.md
```

## Installation & Setup

### Prerequisites

- Python 3.12+
- Node.js 20+
- PostgreSQL 16+
- Docker and Docker Compose (recommended)

### Option 1: Docker Setup

Clone the repository:

```bash
git clone https://github.com/Dhariq27/ARGUS.git
cd ARGUS
```

Configure environment variables:

```bash
cp .env.example .env
```

Start the application:

```bash
docker compose up --build
```

### Option 2: Manual Setup

**1. Configure the database**

Create a PostgreSQL database and configure the connection using the project's `.env` configuration.

**2. Install backend dependencies**

```bash
pip install -r backend/requirements.txt
```

**3. Generate synthetic data (optional)**

```bash
python -m ml.generation
```

**4. Start the backend**

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

**5. Start the frontend**

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

## Application URLs

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| API Documentation | http://localhost:8000/docs |
| Health Check | http://localhost:8000/api/health |

Docker deployment uses the ports configured in `docker-compose.yml`.

## Testing

Backend tests:

```bash
python -m pytest
```

Frontend tests:

```bash
cd frontend
npm test
```

## Responsible AI & Limitations

- All demonstration records are synthetic.
- Risk scores are indicators for investigation, not proof of fraud.
- Human investigators retain decision-making authority.
- Predictive metrics are evaluated against synthetic ground truth.
- Model thresholds require calibration before any real-world deployment.
- The prototype's administrative application does not implement production-grade authentication.

## Future Enhancements

- Active learning from investigation outcomes.
- Improved model calibration and point-in-time evaluation.
- Advanced clinical necessity and pharmacy-specific detection.
- Investigator workload balancing and SLA management.
- Fairness monitoring across specialties and regions.
- Production-grade authentication and access controls.

## Project Information

**Project:** ARGUS – Healthcare Fraud Intelligence

**Category:** AI / Machine Learning / Full Stack Development

**Repository:** https://github.com/Dhariq27/ARGUS

**Developed by:** Mohammed Dhariq I B and Team Apex

---

*ARGUS – From unexplained alerts to evidence-backed intelligence.*
