# Genie Workbench — production-grade Genie tuning

> Talk-track + screen flow for the last 10 minutes of hour 1. We just hand-rolled a benchmark + curation loop in `01_*` through `06_*`. The Genie Workbench is the *productionized* version of that loop. Show it as the path Intel can pick up day-one.

## Repo

[github.com/databricks-solutions/databricks-genie-workbench](https://github.com/databricks-solutions/databricks-genie-workbench)

- FastAPI (Python) + React/Vite frontend, deployed as a **Databricks App**
- Lakebase (managed Postgres) for versioning + change history
- MLflow integration for tracking accuracy lift
- Lakeflow Job DAG drives the optimization loop

## What it does (pitch in 3 bullets)

1. **Build** — agent gathers business requirements + analyzes data sources + generates an initial Genie space config.
2. **Score** — runs a 0–100 quality rubric against best practices: table descriptions, sample questions, instructions, verified queries, metric view usage. Maturity model with "you're at level 2 — to get to 3, do X."
3. **Optimize** — benchmark-driven loop. Compare Genie's SQL against expected answers, recommend curation changes, re-score. MLflow tracks lift.

## Demo flow (10 minutes)

### Step 1 — install + deploy

```bash
git clone https://github.com/databricks-solutions/databricks-genie-workbench
cd databricks-genie-workbench
./scripts/install.sh        # guided wizard, picks workspace + Lakebase
./scripts/deploy.sh          # builds frontend, creates app, sets perms
```

Show the resulting Databricks App URL.

### Step 2 — open the workbench, point it at our `intel-corp-planning` space

- Click "Add space" → paste `space_id`
- Workbench inspects the space and shows the **quality rubric**:
  - Tables: 10/10 ✅
  - Table descriptions: 10/10 ✅
  - Sample questions: 3/5 ⚠️
  - Instructions: present ✅
  - Verified queries: 6/15 (target) ⚠️
  - Metric views referenced: 4/4 ✅
- Maturity score: ~75/100 with "to reach 90, add 9 more verified queries on highly-frequented questions"

### Step 3 — Run the auto-optimize loop

- Click "Optimize against benchmark" → upload our 15-question benchmark JSON (we already wrote it in `05_benchmark_eval.py`)
- Workbench runs each question, diffs Genie SQL vs expected SQL, generates recommendations
- Recommendations are **specific**: "Add verified query for question 'Capacity by BU next 4 quarters' — current Genie SQL forgets `is_future` filter"
- One-click "apply recommendation" → it pushes the verified query into the space

### Step 4 — Show the version history (Lakebase)

- Every change to the space is versioned in Lakebase
- One-click rollback to any prior config
- Change log is the audit trail for prod Genie spaces

### Step 5 — MLflow comparison

- Open the experiment associated with the workbench app
- Show runs: baseline → metric views → verified queries → full curation
- Accuracy curve, per-question breakdown, regression detection

## Pitch to Intel

> *"What we just hand-built in this hour is exactly the pattern this open-source app productionizes. You can fork it, run it inside Intel, and have every Genie space owner go through this same loop with no notebook glue. The semantic-layer-first methodology is the same — the workbench just gives you the UI, the change history, and the MLflow integration out of the box."*

## Pitfalls to call out

- The workbench expects your benchmark to have **expected SQL** (or expected answer values). Investing in that benchmark is the unit of work, regardless of the workbench.
- Some Intel teams will want to run this without the App framework (e.g. on their own infra). The repo is mostly Python — a notebook port is straightforward.
- The 0–100 score is opinionated. Calibrate it to Intel's policies (e.g. you may want "all 10 BUs covered" weighted higher than "instructions present").
