# Databricks notebook source
# MAGIC %md
# MAGIC # 09 — Genie Workbench (live demo reference)
# MAGIC
# MAGIC **Goal:** Introduce the open-source **Genie Workbench** Databricks App as the production-grade companion to everything we built in notebooks 02–05. This notebook is **reference material** — the workshop demo of Workbench is run against an instance the SA pre-deploys; we do not deploy it from here.
# MAGIC
# MAGIC **Repo:** https://github.com/databricks-solutions/databricks-genie-workbench
# MAGIC
# MAGIC ---
# MAGIC
# MAGIC ## What it is
# MAGIC
# MAGIC FastAPI + React Databricks App with three top-level capabilities — all aimed at **systematically improving Genie quality**:
# MAGIC
# MAGIC | Capability | What it does | Maps to our notebooks |
# MAGIC |---|---|---|
# MAGIC | **1. Agent-driven space creation** | An LLM agent inspects a UC schema and stands up a draft Genie space (tables + sample questions + initial instructions) in one click. | Notebooks 00 + 02 + 03 |
# MAGIC | **2. Quality scoring** | Scores any Genie space 0–100 against a 25-point best-practice rubric (table comments, certified queries, instructions, knowledge store coverage, etc.). | Notebook 01 (semantic layer) |
# MAGIC | **3. Benchmark-driven optimization** | Run a benchmark question set, score it, propose semantic-layer fixes, MERGE into the space, re-score. Tracked end-to-end in MLflow with **lift charts** per iteration. | Notebooks 04 + 05 |
# MAGIC
# MAGIC Versioning is in **Lakebase**; the optimization pipeline runs as a Lakeflow Job DAG.

# COMMAND ----------

# MAGIC %md
# MAGIC ## How it slots into the customer rollout
# MAGIC
# MAGIC | Step | Manual notebook path | Workbench path |
# MAGIC |---|---|---|
# MAGIC | Stand up a new Genie space | Run notebook 02 / 03 | "+ New space from schema" wizard |
# MAGIC | Score current quality | Eyeball monitor tab | One-click rubric score (0-100) |
# MAGIC | Run benchmark | Notebook 04 | "Run benchmark" button — same MLflow run pattern |
# MAGIC | Apply fixes | Notebook 05 (manual) | Workbench proposes fixes; reviewer approves; auto-applied |
# MAGIC | Lift across iterations | MLflow experiment view | Built-in lift chart |
# MAGIC | Versioning / rollback | Re-run DAB deploy | One-click rollback in Lakebase-backed history |
# MAGIC
# MAGIC **Recommendation:** start with the manual notebooks (this workshop) so the customer team understands every lever; then deploy Workbench centrally for ongoing operations once 3+ Genie spaces exist.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Live demo flow (what the SA shows)
# MAGIC
# MAGIC The Workbench instance is pre-deployed at:
# MAGIC
# MAGIC > `https://e2-demo-west.cloud.databricks.com/apps/<workbench-app-name>`
# MAGIC
# MAGIC (The exact URL is shared in the workshop pre-read.)
# MAGIC
# MAGIC ### 1. Score the **Corp Planning - Supply** space
# MAGIC
# MAGIC - Workbench connects to the workspace, lists existing spaces.
# MAGIC - Pick "Corp Planning - Supply".
# MAGIC - "Score" button → returns rubric like:
# MAGIC   - Table comments: 9/10 ✅ (covered by notebook 01)
# MAGIC   - Certified queries: 0/10 ❌ (we haven't added them yet — picked up by notebook 05's v3 stage)
# MAGIC   - Knowledge store: 0/10 ❌ (v5 stage)
# MAGIC   - Total: ~62/100 (matches our v1 baseline)
# MAGIC
# MAGIC ### 2. Run the same 15-question benchmark
# MAGIC
# MAGIC - Upload `benchmark/benchmark_questions.json` from this bundle.
# MAGIC - Workbench runs the same Conversation-API loop notebook 04 ran, with the same scorers.
# MAGIC - Results show in a per-question table + an aggregate `result_match`/`correctness` chart.
# MAGIC
# MAGIC ### 3. Optimize loop
# MAGIC
# MAGIC - Workbench proposes a list of fixes ordered by expected lift:
# MAGIC   1. Add 5 certified sample queries (covers 8/15 questions)
# MAGIC   2. Add quarter-format instruction
# MAGIC   3. Add bin-share instruction
# MAGIC   4. ...
# MAGIC - Reviewer approves the changes; Workbench applies them via the Genie REST API.
# MAGIC - Re-runs the benchmark, shows the lift chart.
# MAGIC
# MAGIC ### 4. Versioning
# MAGIC
# MAGIC - Each apply creates a new **Lakebase-backed version** of the space.
# MAGIC - Rollback is one click; we show this with a deliberate bad change → rollback.

# COMMAND ----------

# MAGIC %md
# MAGIC ## What we don't show (and why)
# MAGIC
# MAGIC - **Auto-create from schema:** skipped — we want SAs / SMEs to make the curation decisions, not an LLM.
# MAGIC - **Bulk multi-space management:** out of scope for hour-1; revisit when the customer has 5+ spaces.

# COMMAND ----------

# MAGIC %md
# MAGIC ## After the workshop
# MAGIC
# MAGIC If the customer wants to deploy their own Workbench instance:
# MAGIC
# MAGIC ```bash
# MAGIC git clone https://github.com/databricks-solutions/databricks-genie-workbench
# MAGIC cd databricks-genie-workbench
# MAGIC databricks bundle deploy --target prod
# MAGIC ```
# MAGIC
# MAGIC Pre-reqs: a serverless SQL warehouse, a Lakebase Postgres instance for versioning, and an MLflow experiment for benchmark tracking. The repo's README walks through each.

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** Workbench is the long-term operating platform for Genie quality at enterprise scale; the notebooks in this bundle are the curriculum that explains *why* each Workbench feature exists.
