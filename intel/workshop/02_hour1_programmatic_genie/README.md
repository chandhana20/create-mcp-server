# Hour 1 — Programmatic Genie & Optimization

**Owner:** Chandhana
**Time:** 12:30–13:30 (60 min)
**Audience:** Intel team that has done initial Genie/MAS/KA setup. They've used the UI; today is about doing it the way you'd ship it.

## Story arc (what we walk them through)

1. **Why programmatic at all?** UI clicks are fine for the first prototype, but Intel runs at scale (200 workspaces). You need git-checked-in Genie, repeatable benchmarks, and a feedback loop for accuracy. Show how to do that today.
2. **Build the Genie space programmatically** — SDK call against the synthetic corp-planning catalog. Sample questions are derived from the 3 anchor benchmark questions.
3. **The semantic layer is where accuracy lives.** Add three things in this order, measuring after each:
   - **Metric views** — `revenue`, `units_ordered`, `unfulfilled_units`, `yield_pct`, `yield_variance_pp` defined once in UC, queryable as `MEASURE(metric)`. The Genie space inherits them. (This is the big lift for the "right number" problem from the UC Semantics deck.)
   - **Parametric SQL sample queries** — golden SQL snippets with `:bu`, `:quarter`, `:segment` parameters that teach Genie the join graph and the right way to express the 3 anchor questions. Far higher signal than text instructions.
   - **Instructions** — text-only, used sparingly. Units are USD millions, fiscal year aligns to calendar, "MAG7"-style domain glossary.
4. **Benchmark + accuracy harness** — A 15-question evaluation set with expected SQL or expected aggregate answers. Runs Genie via the Conversation API, scores SQL similarity + answer correctness, logs to MLflow. Run it before/after each layer change to show measurable lift.
5. **Genie Workbench (open-source)** — the production-grade version of what we just hand-rolled. We show the repo, deploy it as a Databricks App, and demo the 0–100 quality score + auto-optimize loop. Intel can pick this up directly.
6. **Genie as an agent tool** — bridge to hour 2. Show the Genie space wired into a Supervisor and as an MCP tool. Ram takes it from there.

## Files in this directory

| File | What it does |
|---|---|
| `01_create_genie_programmatic.py` | SDK + Conversation API. Creates the Genie space, runs the 3 anchor questions, prints SQL + answers. Baseline (zero curation). |
| `02_metric_views.sql` | UC metric views over the corp-planning tables. `revenue`, `unfulfilled_units`, `yield_variance_pp`, etc. |
| `03_parametric_sample_queries.py` | Adds parametric SQL queries + curated examples to the Genie space. |
| `04_instructions.py` | Adds text instructions and clarification prompts (last, sparingly). |
| `05_benchmark_eval.py` | The 15-question accuracy harness. Logs to MLflow. Shows lift after each curation step. |
| `06_before_after_demo.py` | Side-by-side demo: raw-data Genie space vs fully-curated one. Same questions, dramatic difference. Includes the cached/metric-view/authored/escalate routing classifier. |
| `07_business_user_lifecycle.md` | RACI for who needs to be in the room; semantic layer ownership; sharing patterns; cached-vs-fresh question routing; Glean-vs-Genie analogy. |
| `08_genie_workbench_walkthrough.md` | Demo script for the open-source Genie Workbench app. |

## Talk-track timing inside hour 1

| min | beat |
|---|---|
| 0–3 | Why programmatic — git, scale, repeatability. Why business users have to be in the room (`07_business_user_lifecycle.md` §1) |
| 3–8 | Run `01_create_genie_programmatic.py`, ask the 3 anchor questions live on the **raw** space → show baseline accuracy is poor |
| 8–15 | Walk through `02_metric_views.sql` (live with business SME validating definitions), apply, re-ask |
| 15–22 | Run `03_parametric_sample_queries.py`, re-ask, show lift |
| 22–28 | Run `04_instructions.py`, re-ask, smaller lift — call out leverage hierarchy |
| 28–38 | Run `05_benchmark_eval.py`, walk through MLflow comparison across the 4 runs |
| 38–46 | **Before/after demo** (`06_before_after_demo.py`): side-by-side raw vs curated, complex business question routing (verified / metric view / authored / escalate), sharing pattern |
| 46–53 | Business-user lifecycle + sharing (`07_business_user_lifecycle.md` §3-4): how a business user uses + shares + escalates |
| 53–58 | Genie Workbench (`08_genie_workbench_walkthrough.md`) |
| 58–60 | Bridge to hour 2: Genie as a tool in Supervisor + MCP server |
