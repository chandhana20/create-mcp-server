# Intel Workshop — FAQ

**Audience:** Intel team (Corp Planning, Supply Chain 360, Supplier 360, Product Design) + Databricks Product & Engineering reviewers
**Purpose:** Comprehensive answers to questions Intel has raised over the last year via Slack (Eric Begg ↔ CP) and email (Sapna Kapoor, Vaishnavi Prahlad, Anirmita Somchaudhuri, Ajith T, Dheepa Seenivasagam). Topics organized so the workshop can walk through them and so P&E can identify open product gaps.
**Last refreshed:** 2026-05-08
**Authors:** Chandhana Padmanabhan (Databricks SSA), Eric Begg (Databricks AE)
**Status legend:** [ANSWERED] confirmed answer · [WORKAROUND] best practice today · [ROADMAP] product roadmap item · [GAP] open product gap · [ASK] open ask back to Intel

---

## How to use this doc

- **Workshop facilitators** — scan the Q-list per cluster, walk Intel through [ANSWERED] and [WORKAROUND] entries. Park [ROADMAP] / [GAP] for the roadmap section at end of day.
- **Product & Eng reviewers** — focus on entries flagged [GAP] (gaps Intel is actively hitting) and [ROADMAP] (timeline asks). Each has the verbatim Intel ask and source thread/date so you can ground the conversation. Use this as the running input list when prioritizing the Intel roadmap.
- **Intel attendees** — every question here is something your team raised. Tell us which ones we got wrong or missed.

---

## 1. Genie Spaces — Sources, Tuning, Filtering

### Q1.1 — Does it matter if Genie sources are views vs tables? [WORKAROUND]
**Asked:** Eric, Slack 2026-01-29 — *"would it matter if these genie data were all based on views and not tables?"*
**Answer:** Genie works on both. Views are recommended when you want to encapsulate joins, hide PII columns, or apply row-level filters by `current_user()`. Two caveats: (1) ensure the view has a clear `COMMENT` and column-level COMMENTs (Genie reads these as semantic context); (2) avoid views with non-deterministic functions or unsupported pushdowns — these can hurt SQL generation. For Intel's Corp Planning use case we recommend Silver/Gold *materialized views* (UC managed) plus plain views for security/PII abstraction.

### Q1.2 — How do we handle filtering when categorical values are near-duplicates (e.g., "closed" vs "closed: final")? [WORKAROUND] + [GAP]
**Asked:** Eric, Slack 2026-01-29 — *"they were asking for 'closed' and the statuses were 'closed' and 'closed: final' — if we abstract this away from Intel, how do we approach filtering when the field names are so close"*
**Best practice today:**
- Normalize the categorical at the data layer (UPPER/LOWER + canonicalization mapping table) and expose the canonical column to Genie. Keep the raw column hidden via a view.
- Use **General Instructions** to teach Genie the synonym set ("'closed' includes 'closed: final' unless user specifies 'final only'").
- Add a **Verified Parametric SQL Query** that takes a status arg and uses `IN (...)` against the canonical set.
**[GAP] P&E ask:** Native fuzzy/case-insensitive value matching with admin-curated synonyms inside the Genie space (avoid forcing every customer to build their own canonicalization layer).

### Q1.3 — Best practices to tune a Genie space? [ANSWERED]
**Asked:** Eric, Slack 2026-01-29 — *"did we create a guidance on these approaches to tuning genie spaces?"*
**Answer:** Yes — the canonical sequence we apply at GM (65% → >90% accuracy) and NVIDIA:
1. Start small — ≤5 tables, all with rich UC `COMMENT`s and column-level descriptions.
2. Add **UC Metric Views** for any metric a business user would name (revenue, units, yield). Use `MEASURE()` so Genie produces consistent SQL for the same KPI.
3. Add **Verified Parametric Queries** for the top 10 questions (templated SQL with named params).
4. Add **General Instructions** in the order: synonyms → preferred joins → filter defaults → output formatting.
5. Build a **benchmark set** (20–50 Qs labeled easy/medium/hard) and run it after every change. We track lift in MLflow.
6. Use the **Monitoring tab** for production triage; promote thumbs-up authored SQL into Verified Queries.

We will demonstrate this exact loop in Hour 1 of the workshop with the Corp Planning synthetic dataset.

### Q1.4 — Genie isn't deterministic — how do we move spaces dev → qa → prod? [ANSWERED]
**Asked:** Eric, Slack 2026-01-30 — *"since Genie is not an LLM and not deterministic, moving spaces from dev->qa->test is a diff type of process than a pipeline"*
**Answer:** Two-axis problem: artifact migration + behavioral validation.
- **Artifact migration:** Genie space export/import API. We recommend storing the exported JSON in git, packaging via **Databricks Asset Bundles (DABs)**, and promoting via GitHub Actions: dev → staging UAT → prod.
- **Behavioral validation:** Run the benchmark suite (Q1.3 step 5) at every promotion; gate the deploy on accuracy & SQL-equivalence thresholds. We have an MLflow harness pattern we'll demo.
- **Source-of-truth folders:** keep the dev space under `/Shared/<domain>/genie_spaces/` so SMEs co-edit; UAT and prod pull from the exported config.
**[ROADMAP] Open with product:** Genie spaces are not yet UC objects — the export/import API is the only programmatic surface. UC-native Genie space objects with permission inheritance is the requested direction.

### Q1.5 — Can we share Genie spaces across 200+ (Intel has 700+) workspaces? [WORKAROUND] + [ROADMAP]
**Asked:** Eric, Slack 2026-02-04 + 2026-03-19 — *"Intel has 700+ workspaces… they want to be able to create, share genie spaces across 200 workspaces."*
**Answer today:**
- **Genie space objects** are workspace-scoped (not yet UC-native).
- **Recommended pattern:** central "consumption" workspace per LOB hosts the Genie space; underlying tables live in UC and are shared via catalog binding or Delta Sharing across all 700 workspaces. Users from any workspace either (a) jump to the consumption workspace via SSO link, or (b) hit a **central MCP/Genie endpoint** (Databricks App) that calls the space remotely.
- This aligns with Eric's *"one workspace for consumption/analytics/ai per LOB"* proposal (doc: `1Z7q8HDUYRy9gr-5KLWj4g7gSbEgE7jvywVX1BounrzU`).
**[ROADMAP] P&E ask:** UC-native Genie space objects so a single space is governed once and visible from any workspace bound to the metastore — same model as tables today.

### Q1.6 — How do we get a Supervisor → Genie pattern that returns both the answer AND the SQL it ran? [WORKAROUND]
**Asked:** Eric, Slack 2026-01-29 — *"the Supervisor to Genie seems like we should have a boilerplate way of getting the answer and the query"*
**Answer:** Today the Genie Conversation API returns both `query_text` and `result` in the message envelope. We'll ship a small wrapper UC function (`query_genie(question)`) that returns `{sql, description, results}` JSON — the Supervisor can render answer to user and persist SQL to a feedback table for SME review. Pattern is in the MCP Technical Guide (`1TkphmR50guemcLnN-Fm1Dy6ODt_0GeyNeQTckQOd4vA`) and we'll ship it in the workshop notebooks.

---

## 2. Genie Permissions, Visibility & Monitoring

### Q2.1 — Why doesn't `CAN VIEW` expose SQL queries, joins, sample queries, or instructions? [GAP]
**Asked:** Anirmita Somchaudhuri (Intel Product Engineering), email 2026-05-04, escalated by Sapna Kapoor — *"Business users are being given read access to Genie and with read access context details are not visible fully, mainly the sql expressions, joins and sample queries. There are super users in business community who have technical expertise to understand and partner with us for refining/correcting genie context."*
**Current behavior:** 4 permission levels — `CAN MANAGE` / `CAN EDIT` / `CAN RUN` / `CAN VIEW`. `CAN VIEW` shows the high-level space description but hides SQL expressions, joins, sample queries, and instructions. `CAN RUN` exposes nothing.
**Workaround:** Grant SME super-users `CAN EDIT` on a *staging copy* of the prod space, or build a sidecar dashboard that materializes the metric definitions for review. Neither is a great answer.
**[GAP] P&E ask (priority):** A "context-read" tier between `CAN VIEW` and `CAN EDIT` — exposes SQL, joins, instructions, sample queries; no edit. Or: an "Export Context" button that generates a markdown/JSON dump of the space config for offline review. **Sapna repeated this on May 8 as a top open.**

### Q2.2 — Can we monitor research-agent (Genie Agent mode) questions? [GAP]
**Asked:** Sapna Kapoor email 2026-05-06 — *"Agent monitoring is disabled."* Eric May 6 — *"Monitoring Genie Agent mode — can you confirm that these are still not visible under Monitoring?"*
**Current:** The Monitoring tab on a Genie Space surfaces Chat-mode questions but **not Agent (research) mode** invocations. Intel cannot see what business users have asked through the Agent path.
**Workaround:** Enable trace logging at the Supervisor wrapper layer (MLflow trace) and surface in a custom dashboard. Loses the Genie-native monitoring affordances.
**[GAP] P&E ask:** Parity in Monitoring tab between Chat and Agent modes. Same filters (date, user, score, latency).

### Q2.3 — Can we get Genie space metadata from system tables? [GAP]
**Asked:** Sapna Kapoor email 2026-05-08 — *"Is there a way we can get Genie name and config details from databricks system tables, currently only space id is available… It is not a scalable model to extract information – Genie name, feedback, benchmarks, config details etc."*
**Current:** `system.access` exposes `space_id` for Genie audit events but not the human-readable name, owner, or config. Each piece is in a different API.
**Workaround:** Nightly job that lists spaces via API, joins to `system.access` on `space_id`, lands a UC table for governance reporting. We'll provide the notebook.
**[GAP] P&E ask:** A `system.ai.genie_spaces` (or equivalent) system table that surfaces name, owner, last_modified, table_refs, metric_view_refs, verified_query_count, instruction_count, monitoring stats — keyed by `space_id`.

---

## 3. Genie Outputs & Export

### Q3.1 — Can we get CSV export instead of only Excel? [GAP]
**Asked:** Sapna Kapoor email 2026-05-08 — *"Only excel download is available. Responses with custom tables can't be exported in xls format. Add csv export option."*
**Current:** Genie chat responses export to xlsx; custom-table-rendered responses fail to export at all.
**Workaround:** Use the Conversation API to fetch the result, write CSV server-side; surface a "Download CSV" link in the wrapping app. Not in-product.
**[GAP] P&E ask:** Native CSV export on every Genie response, including custom tables. Default 5K row limit applies; if user needs more, return signed URL to a SQL warehouse query.

### Q3.2 — What's the row limit on a Genie response? [ANSWERED]
**Answer:** 5,000 rows by default in the Conversation API result envelope. For larger result sets we recommend the Genie space write to a temp table and return the table name + row count; the front-end app then queries the warehouse directly.

### Q3.3 — How do we handle a result that exceeds a few thousand rows in Supply Chain 360? [WORKAROUND]
**Asked:** Ajith T email 2026-05-07 — *"Some of the table would contain half a million or more records… for a single question, I don't think the result could exceed more than a few thousand records. We shall discuss some features in the agent / UI where when the result exceeds certain number of rows, the data output could be downloaded in CSV or excel."*
**Recommendation:** In the wrapping app, detect `row_count > 1000` → render a sample (top 100) + "Download Full Result" button that triggers an async warehouse query with the same SQL. We'll ship this pattern as part of the MAS+App reference architecture.

---

## 4. Multi-Agent Supervisor (MAS) — GA, APIs, CI/CD

### Q4.1 — Is the Supervisor Agent (MAS) GA? What's the API roadmap? [ROADMAP]
**Asked:** Vaishnavi Prahlad email 2026-04-27 (with Sachin, Venkadeshwaran cc), Eric reply 2026-05-06.
**Answer (Eric, verbatim):** *"APIs out of Beta — it appears the plan is to go to Public Preview then GA but there is no timeline yet. They are currently terraform compatible."*
- **Supervisor Agent product:** GA as of recent announcement.
- **APIs:** still Beta; PP planned, then GA. No date.
- **Terraform:** compatible today (Beta).
- **AI Gateway:** **required** for the Supervisor API.
**[ASK] Ask back to product:** Provide an indicative quarter for Supervisor APIs PP → GA. Intel needs this for their FY27 productionalization plan.

### Q4.2 — How does governance work for the Supervisor Agent — does it follow Genie space access? [WORKAROUND]
**Asked:** Vaishnavi Prahlad email 2026-04-27 — *"will the governance follow according to the genie space access"*
**Answer:** Today, MAS calls each underlying tool (Genie space, UC function, Vector Search index) **as the calling user via OAuth passthrough**, so the user's existing UC grants on those tools are enforced. The Supervisor Agent itself is exposed as a Mosaic AI Model Serving endpoint; access to invoke the endpoint is controlled separately via endpoint permissions.
**Recommended pattern (CP):** Wrap the Supervisor endpoint in a **UC Function** (Python UDF that calls the endpoint). This makes it a UC-securable object — `GRANT EXECUTE` controls invocation, audit goes to `system.access`, lineage works. This is what we showed in the MCP Technical Guide.
**[ROADMAP] P&E ask:** Native Supervisor Agent as a UC object with grants and lineage so the UC-Function-wrapper isn't required.

### Q4.3 — How do we do CI/CD for MAS and Apps? Genie migration is API-only; is it the same for MAS/App? [WORKAROUND] + [ROADMAP]
**Asked:** Sapna Kapoor email 2026-05-08 — *"Currently Genie migration is via API as Genie is not a UC Object. Would it be same for MAS and APP. Need a easier way to migrate MAS and apps to higher environments."*
**Answer today:**
- **Genie:** export/import API → DAB → GitHub Actions (see Q1.4).
- **MAS:** Terraform provider supports the Supervisor Agent + endpoint config. `databricks_serving_endpoint` + `databricks_app` resources. Bundle in DAB; promote via Actions.
- **Databricks Apps:** `databricks bundle deploy --target prod` works today; secrets reference per-environment scopes.
**[ROADMAP] P&E ask:** A single DAB resource type for "Genie space" (today only available via raw API call inside a job step) so the entire dev→qa→prod loop is declarative.

### Q4.4 — Can we expose MAS on a UI for users? [WORKAROUND] + [ROADMAP]
**Asked:** Sapna Kapoor email 2026-05-08 — *"Current App integration needs oauth for serving endpoint which is in PP. Need a way to expose MAS on a UI for users. Options: MAS With DB One (unavailable currently), DB APP with user authentication, Custom app outside databricks."*
**Three options today:**
1. **Databricks App + OAuth passthrough** — recommended. Works now in PP. The App auto-injects `x-forwarded-access-token`; the App calls the Supervisor endpoint as the user. We'll ship a reference App in the workshop.
2. **Databricks One** — chat surface; Supervisor-in-DB-One not yet shipped (no update per Eric May 6).
3. **External app (Streamlit/Next.js outside Databricks)** — uses Databricks SDK + service principal or user-OAuth flow. More work, full UI flexibility.
**[ROADMAP] P&E ask:** OAuth-for-serving-endpoints to GA so option 1 is fully production-blessed. **Sapna flagged this is gating their Supplier 360 launch.**

### Q4.5 — Can we monitor and bill the Supervisor Agent? [WORKAROUND] + [GAP] (billing query)
**Asked:** Vaishnavi Prahlad May 5 — *"Cost clarification — we executed a few queries"* / Eric May 5 — *"can you send over the billing query you executed?"*
**Answer:**
- **Cost** — Supervisor Agent invocations show up in `system.billing.usage` under serving endpoint usage_type. Underlying tool usage (Genie, Vector Search, UC function) bills separately. Provide consolidated view via a dashboard joining `usage` + `endpoint_id` + `space_id` mappings.
- **Quality monitoring** — MLflow Trace UI for the Supervisor; per-tool trace spans visible.
**[GAP] Open:** Intel ran a billing query and got numbers we couldn't reconcile. Need Vaishnavi to share the query she executed; CP/Eric to verify against `system.billing.usage` and reconcile (action: Eric).

---

## 5. Knowledge Assistant (KA) & Information Extraction

### Q5.1 — Information Extraction quality is below Intel expectations. [ANSWERED] (status update) + [ROADMAP]
**Asked:** Eric, Slack 2026-02-19 — *"Intel doing stuff with Information Extraction and not happy with results."*
**Latest from Apr 7 call:** Information Extraction was updated to support **PDFs natively**, plus a **document-parsing agent for PowerPoints and Word docs**. Intel's Corp Planning team is the new use case (Dheepa).
**Workshop plan:** Re-baseline IE quality on Corp Planning's PDFs in the Hour 2 lab; capture lift vs the prior result Intel was unhappy with.
**[ROADMAP] P&E ask:** Continue feature ramp; specifically, Intel cares about layout-preserving extraction from RFx PDFs, semi-structured tables in supplier specs.

### Q5.2 — What's the doc-parsing agent and which formats? [ANSWERED]
**Answer:** New feature shipped in the Knowledge Assistant pipeline; parses PDF, DOCX, PPTX with structure preservation (headings → metadata, tables → typed records). Powers KA retrieval and IE jobs. Workshop will demo end-to-end on a Corp Planning sample.

### Q5.3 — When should we use KA vs Genie vs MAS? [ANSWERED]
**Decision tree:**
- **Unstructured data (PDFs, contracts, supplier docs)** → KA.
- **Structured (warehouse tables)** → Genie.
- **Mixed / multi-step / cross-domain** → MAS with KA + Genie + (optional) Vector Search as tools.
- **Internal team chat surface, low complexity** → Databricks One Chat (with the caveat in Q9.1 about chat history).

---

## 6. MCP — Single Endpoint, Multi-Tool, External Clients

### Q6.1 — How do we architect a single MCP endpoint that hosts multiple tools (Genie + UC functions), like Snowflake does? [ANSWERED]
**Asked (verbatim):** Eric relaying Intel, Slack 2026-03-12 — *"How can we architect an agent (such as an MCP server) on Databricks that is accessible via a URL and capable of hosting multiple tools like Genie or AI functions—each tied to a single MCP endpoint? Specifically, how do we deploy agents (potentially deployed on other VMs), ensure each tool is tightly associated with its endpoint, and replicate a similar workflow to what we do with Snowflake?"*
**Answer:** Yes — exact pattern. Bundle tools in a `mcp_tools.yaml` (Genie space IDs, UC function names, Python tools). Deploy as a **Databricks App** → single HTTPS endpoint, all tools listed under it.
- Reference: `ai-dev-kit/databricks-mcp-server`
- Docs: `docs.databricks.com/aws/en/generative-ai/mcp/custom-mcp`
- Intel-specific tech guide: doc `1TkphmR50guemcLnN-Fm1Dy6ODt_0GeyNeQTckQOd4vA`

### Q6.2 — How does Databricks compare to Snowflake's MCP server? [ANSWERED]
**Differentiators (full table in MCP Tech Guide):**
1. **Genie-as-a-tool** — Databricks-only; Snowflake's Cortex Analyst is a separate API and **cannot be called as an MCP tool**.
2. **Per-function governance** — `GRANT EXECUTE` per UC function. Snowflake grants at the MCP-server level (all-or-nothing).
3. **User identity preservation** — OAuth passthrough preserves the calling user end-to-end (RLS/CLS still enforced). Snowflake MCP runs as service role, user identity is lost.
4. **Custom Python tools** — any Python function as a tool. Snowflake limited to SQL-based tools.
5. **Cross-account sharing** — UC sharing + HTTPS endpoint vs replicate the MCP server per account.

### Q6.3 — Auth for external clients (Cursor, Claude Desktop, Copilot)? [ANSWERED]
**Answer:** Deploy MCP server as a Databricks App. App-level OAuth handles user auth; `x-forwarded-access-token` is auto-injected; the MCP server uses it to call Genie/UC functions as the user. No PATs, no service-principal-in-user-path, no hard-coded secrets. Genie API token (still required for the API itself) lives in Databricks Secrets, owned by service principal.

### Q6.4 — Can the same MCP endpoint serve internal and external users across multiple workspaces? [ANSWERED]
**Answer:** Yes. Deploy once in the central LOB workspace; HTTPS endpoint is workspace-agnostic. UC grants control which users can invoke which tools. Same governance model as your shared tables.

---

## 7. Vector Search & Latency

### Q7.1 — Vector Search filter / metadata size limits — what's the resolution? [ROADMAP]
**Asked:** Eric, Slack 2026-02-08 — Intel Product Design team filed ASQ in Sept 2025; doc `1VeHT-3fofb6fYTm0_viizlsljDR3eXrYCHiqpMtBp1I`. Latency is the primary concern.
**Status:** ASQ open. Intel pushing for PM engagement.
**[ROADMAP] P&E ask:** Status update on metadata-filter caps, max payload per record, p95 query latency at Intel scale. **Eric is pulling in Yossi + product.**

### Q7.2 — Lakebase pgvector as a low-latency alternative? [WORKAROUND]
**Suggested by:** Databricks engineer (Slack 2026-02-19) for Intel's latency concern.
**Answer:** Lakebase Postgres + pgvector is a viable pattern when (a) latency budget is single-digit ms, (b) corpus is moderate (millions, not billions), (c) you need transactional consistency between vectors and structured side data. Trade-offs vs Vector Search: lose hybrid lexical-vector ranking, lose managed scale beyond Lakebase node sizes, gain Postgres familiarity + low latency. **Recommend benchmarking both** for the Product Design corpus.
**Workshop plan:** quick side-by-side on a small Intel-shaped index in Hour 2.

---

## 8. Semantic Layer — Metric Views, Knowledge Graph, Ontologies

### Q8.1 — What is the UC semantic layer story today? [ANSWERED]
**Answer:** Three layers, increasing leverage:
1. **UC Metric Views** — YAML-defined measures, dimensions, joins. `MEASURE()` function for consistent metric SQL. **GA today**, used inside Genie and any DBSQL query.
2. **Verified Parametric Queries** — templated SQL, SME-curated, exposed to Genie as canonical answers. **GA in Genie spaces.**
3. **Semantic Models** — relationship model across metric views (private preview); knowledge-graph-style. Roadmap: GA in 2026.

### Q8.2 — How does this map to Knowledge Graph / Ontology? [ROADMAP]
**Asked:** Eric prep notes Slack 2026-02-04 — KG/ontology session for Intel.
**Position:** Metric Views = the measure layer. Relationship-model-across-metric-views (PP) = the entity-relationship layer. Together they're a logical knowledge graph anchored in UC. Domains + Data Discovery (blog: `databricks.com/blog/unified-data-discovery-business-context-unity-catalog`) close the curation loop.
**Workshop plan:** loop in semantic-modeling SME (UJ8JTSFL1) for the Intel KG ASQ deep-dive.

### Q8.3 — Genie + glossary + synonyms — same problem as Glean's per-tenant semantic model? [ANSWERED]
**Reference:** `references/glean_comparison.md` in the Intel workshop folder. Glean's semantic model + caching maps cleanly onto Genie metric views + UC graph + verified queries. The hour-2 supervisor demo runs Glean + Genie + Vector Search side-by-side as tools.

---

## 9. Databricks One vs MAS vs Agent Bricks (Surface Decisions)

### Q9.1 — When should Intel use Databricks One Chat vs MAS vs Agent Bricks? [ANSWERED]
**Decision tree (CP):**
- **Want a chat surface bound to a few Genie spaces; no agentic steering needed; users want quick analytics chat** → Databricks One Chat.
- **Want explicit agent workflow, tool selection, multi-step reasoning, custom system prompt** → MAS / Supervisor Agent.
- **Want a no-code / low-code build of a chatbot for end users** → Agent Bricks.
**Caveats:**
- **Chat history gap in Databricks One** — known, no current persistence layer for prior turns. Eric raised it Slack 2026-01-30. Workaround: caching layer in front of Databricks One (pattern from GSK in InvestTech).
- **Supervisor inside Databricks One / Genie** — not shipped (Eric May 6: *"no update on Supervisor in Genie/DBx One"*).

### Q9.2 — Why is the Intel Product Design team claiming Genie Agent gives better answers than Chat? [ASK]
**Asked:** Apr 7 call, 11,500 active weekly users on Genie at Intel Product Design. Team claims Agent API > Chat. Eric: *"unusual given other customer successes with Chat."*
**Status:** We have not been able to get specifics on what tests they ran or what "better" means.
**[ASK] Ask back to Intel:** Send the test set + sample answers (Chat vs Agent) so we can reproduce and either confirm or root-cause.

---

## 10. Federation — SAP HANA

### Q10.1 — How do we create a Lakehouse Federation connection to SAP HANA with auth enabled? [GAP]
**Asked:** Sapna Kapoor email 2026-05-08 — *"Unable to create a federated connection to SAP HANA"* / *"Steps to create a federated connection to SAP HANA with authentication enabled."*
**Status:** SAP HANA is supported by Lakehouse Federation; Intel is hitting an auth-config error.
**Action:** CP to follow up with the federation product team for the latest auth setup steps (basic vs Kerberos vs JDBC keystore options) and reproduce on Intel's HANA endpoint.
**[GAP] P&E ask:** Step-by-step doc for HANA-with-auth federation, ideally with a screenshot walkthrough — this is the second customer to ask in 60 days.

---

## 11. AI Functions — Performance & Compute

### Q11.1 — Why is `ai_classify` slow on a small SQL warehouse? [WORKAROUND]
**Asked:** Eric, Slack 2026-02-11 — *"20 records → 4.3s; 4096 records projected ~15 min; 48 min still going."*
**Root cause:** Intel was running on **all-purpose compute** initially. AI Functions are designed for **Serverless or SQL Warehouse** compute.
**After switch:** 1000 rows in 8s; 8000 rows in **14 min** (vs Pranav's earlier 45 min reference).
**Best practice:**
- Always Serverless or SQL Warehouse for AI Functions.
- Scaling is non-linear — concurrency expands as the warehouse spins up worker instances.
- For 8K+ row classification, prefer Serverless with auto-scaling enabled.

### Q11.2 — What concurrency limits apply? [ANSWERED] + [ASK]
**Asked:** Ajith T, email 2026-05-07 — *"in terms of concurrency, are there any limitations that only these many users can use the solution at a time?"*
**Answer:**
- **Genie Conversation API:** ~5 QPM free tier; higher with provisioned throughput. Exponential backoff recommended in client.
- **SQL Warehouse:** scales by warehouse size + auto-scale max clusters. T-shirt size determines concurrent query slots.
- **Model Serving (Supervisor endpoint):** scale-out controlled by `min_provisioned_throughput`/`max_provisioned_throughput`. Latency goal sets the right size.
- **Vector Search:** queries-per-second per index, depends on tier.
**[ASK] Ask back to Intel:** Tell us expected concurrent users for Supplier 360 (Ajith said 10–20 → 100s). We'll size the endpoint + warehouse accordingly.

---

## 12. Workspace Strategy

### Q12.1 — Should Intel keep its 700+ workspace footprint or consolidate? [WORKAROUND]
**Eric's proposal (Slack 2026-04-01, doc `1Z7q8HDUYRy9gr-5KLWj4g7gSbEgE7jvywVX1BounrzU`):** **One workspace per LOB for consumption/analytics/AI**. Source-of-truth data stays distributed; consumption surface (Genie spaces, MAS endpoints, Apps, dashboards) is centralized per LOB.
**Why:** Reduces Genie space duplication (today's gap), simplifies governance, enables one MCP/MAS endpoint per LOB consumed by all team workspaces.
**Workshop content:** Walk through the LOB-consumption-workspace pattern as part of "production architecture" in Hour 1.

### Q12.2 — Will workspace consolidation block our access patterns? [ANSWERED]
**Answer:** No. UC catalog binding lets users from any workspace query data; Genie/MAS endpoints are HTTPS-callable from any workspace via service principal or OAuth. Users still log into their team workspace for development; consumption hits the central one.

---

## 13. Production Path — DABs, GitOps, GA-only

### Q13.1 — Intel will only run on GA features. Where does that leave us? [ROADMAP]
**Asked:** CP, Slack 2026-01-30 — *"I can [sense] Intel only going for GA supported code."*
**Inventory (as of 2026-05):**
| Component | Status |
|---|---|
| Genie Spaces (Chat) | GA |
| Genie Conversation API | GA |
| Genie Agent mode | Public Preview |
| UC Metric Views | GA |
| Verified Parametric Queries | GA |
| Mosaic AI Model Serving | GA |
| Supervisor Agent (product) | GA |
| Supervisor Agent APIs | Beta → PP → GA (no date) |
| AI Gateway | GA (required for Supervisor API) |
| Knowledge Assistant | GA |
| Vector Search | GA |
| Lakebase Postgres | PP / GA tier-dependent |
| Databricks Apps | GA |
| Databricks Apps OAuth-for-serving-endpoint passthrough | PP |
| Lakehouse Federation (SAP HANA) | GA |
| MCP Custom Server | GA |
| Information Extraction | GA |
| Doc-parsing agent (PDF/DOCX/PPTX) | GA |
| Databricks One Chat | GA |
| Supervisor in Databricks One | Not shipped |

**[ROADMAP] P&E ask:** ETA on Supervisor APIs PP→GA and OAuth-for-serving-endpoint GA — both gate Intel's Supplier 360 / Supply Chain 360 launches.

### Q13.2 — What's the GitOps reference architecture? [ANSWERED]
**Pattern (Slack 2026-01-31, codified):**
- Build in **Dev workspace** under `/Shared/<domain>/genie_spaces/`
- Export config → check into git
- DAB defines: Genie space JSON, UC metric views YAML, Supervisor endpoint config, Databricks App
- GitHub Actions: `validate` → `deploy_staging` → `run_benchmark` → `deploy_prod`
- Promotion gated on accuracy threshold (we'll set the bar in Hour 1).

---

## 14. App Integration Patterns

### Q14.1 — What auth pattern should the Supplier 360 / Supply Chain 360 app use? [WORKAROUND]
**Recommendation:** Databricks App + OAuth passthrough.
- Single sign-on via Intel IdP.
- App auto-injects user's OAuth token to all backend Databricks calls (Supervisor endpoint, UC functions, Genie API).
- Each Databricks call runs as the user — RLS/CLS, audit, and grants all work.
- No PATs, no service-principal-in-user-path, no hard-coded creds.
**Caveat:** OAuth-for-serving-endpoints is in PP today; `databricks_app + service principal` fallback works while we wait for GA.

### Q14.2 — Concurrency / scaling for the Supplier 360 MVP? [ANSWERED] + [ASK]
**Ajith planned 10–20 users at MVP, scaling to 100s.**
- App: Databricks Apps auto-scale.
- Supervisor endpoint: provision `min=1, max=4` to start; tune on telemetry.
- SQL warehouse behind Genie: 2X-Small auto-scaling 1–4 clusters covers 10–20 concurrent.
- Vector Search index: standard tier.
**[ASK] Ask back to Intel:** Confirm peak concurrent estimate post-launch so we right-size before scale-up.

---

## 15. Cost & Sizing

### Q15.1 — How much will the workshop compute cost? [WORKAROUND]
**Asked:** Eric / Intel, Slack 2026-03-19.
**Answer pattern:** One shared SQL warehouse (Small) for the workshop. Cost roughly equal to **(Small warehouse $/hr) × (workshop hours)** because Genie + AI Functions + ad-hoc queries all hit the same warehouse. CP will pull NVIDIA / GM workshop usage data and provide a $/attendee estimate ahead of the May 20 workshop.
**[ASK] Action:** CP to share workshop cost estimate by 2026-05-15.

### Q15.2 — How do we attribute cost per Genie space / per app in production? [ANSWERED]
**Answer:** `system.billing.usage` joined to the warehouse / endpoint / app ID. Tag warehouses with cost-center and the same tag flows into billing. We'll provide the dashboard SQL.

---

## 16. AI Gateway vs Azure Foundry

### Q16.1 — How do we position AI Gateway against what Intel gets through Azure? [ROADMAP]
**Asked:** Eric, Slack 2026-03-14 — *"have you ever had to compare our AI Gateway to what customers get through Azure?"*
**Comparison points (CP draft, P&E to validate):**
- **Governance:** AI Gateway logs every model call to UC; per-model rate limits; PII redaction policies; native audit. Azure has policies but not UC-native.
- **Multi-model routing:** AI Gateway abstracts OpenAI/Anthropic/Mosaic foundation models behind one endpoint. Azure Foundry similar, less integrated with UC.
- **Cost:** AI Gateway billed via Mosaic Serving; Azure usage billed separately.
**[ROADMAP] P&E ask:** A 1-page comparison sheet vs Azure Foundry that we can take into Intel.

---

## 17. Roadmap Contacts (Genie / Agent Bricks / Lakeflow)

| Product | PM |
|---|---|
| Genie | Miranda |
| Agent Bricks | Elise Gonzalez |
| Lakeflow Connect | Elise Jurus |

(Per Apr 7 Eric/CP call.) When Intel asks roadmap questions in clusters 1–5, route through these PMs.

---

## 18. Reference URLs (verbatim from Slack/email)

- **Workshop agenda doc** — `1sOTWtg5xFWX4Bv3p1dS0HuC9zKvtgn_rimIdmf8k5gs`
- **Eric/CP Apr 7 call notes** — `1W-Aif0f8Ej4BigP-aV_wF3jxS8mhF6n2MMOEdMVUhIM`
- **MCP Intel Technical Guide** — `1TkphmR50guemcLnN-Fm1Dy6ODt_0GeyNeQTckQOd4vA`
- **One-workspace-per-LOB proposal** (Eric) — `1Z7q8HDUYRy9gr-5KLWj4g7gSbEgE7jvywVX1BounrzU`
- **Vector Search filter/metadata Intel doc** — `1VeHT-3fofb6fYTm0_viizlsljDR3eXrYCHiqpMtBp1I`
- **Custom MCP docs** — https://docs.databricks.com/aws/en/generative-ai/mcp/custom-mcp
- **AI Dev Kit MCP server** — https://github.com/databricks-solutions/ai-dev-kit/tree/main/databricks-mcp-server
- **Snowflake MCP comparison ref** — https://www.snowflake.com/en/developers/guides/getting-started-with-snowflake-mcp-server/
- **Data Discovery + Domains blog** — https://www.databricks.com/blog/unified-data-discovery-business-context-unity-catalog
- **Workshop response sheet** — https://docs.google.com/spreadsheets/d/1kU-ZN2YkaSorNQsPf2t3k1mEpK0BBlzwFBRcXuUql90/edit

---

## 19. Open Asks Back to Intel (Workshop Pre-Reads)

1. Total workshop attendee count and roles (DEs, analysts, SMEs, leadership).
2. Real Corp Planning dataset access (or volunteer screen-share) for Hour 2 — strict-access workaround if needed.
3. Existing architecture diagrams for any current Intel Genie deployment (Product Design, Sandbox IT).
4. Test set + sample answers proving Genie Agent > Chat (per Q9.2).
5. Peak concurrent-user estimate for Supplier 360 / Supply Chain 360 post-launch (per Q14.2).
6. Vaishnavi's billing query (per Q4.5).
7. Intel evaluation criteria for Genie quality — what scores qualify for prod sign-off.
8. Confirm IDE for Hour 2: VS Code + GitHub Copilot vs fallback to Claude Code.

---

## 20. Top 10 Open Product Gaps for P&E (TL;DR)

For Product & Eng skim — these are the items Intel is **actively blocked on** or **repeatedly raising**:

1. **Genie context-read tier** between `CAN VIEW` and `CAN EDIT` — exposes SQL/joins/instructions for SME review without granting edit. (Q2.1) — **raised by Sapna twice, Anirmita once**
2. **Monitoring tab parity** for Genie Agent (research) mode vs Chat. (Q2.2)
3. **`system.ai.genie_spaces` system table** for governance reporting at scale. (Q2.3)
4. **Native CSV export** including custom-table responses. (Q3.1)
5. **UC-native Genie space objects** with grants/lineage so cross-workspace sharing works without consumption-workspace pattern. (Q1.5)
6. **Supervisor Agent APIs PP→GA timeline.** (Q4.1) — gates Intel productionalization
7. **OAuth-for-serving-endpoints GA.** (Q14.1) — gates Supplier 360 launch
8. **DAB-native Genie space resource type** (today: raw API call inside a job step). (Q4.3)
9. **Native fuzzy/case-insensitive value matching with synonyms** in Genie. (Q1.2)
10. **SAP HANA federation auth setup doc / fix.** (Q10.1) — second customer in 60 days

---

## 21. Change log

- **2026-05-08** — Initial FAQ assembled from 12 months of Slack DM (Eric Begg) + Intel email threads (Sapna, Vaishnavi, Anirmita, Ajith, Dheepa) + Apr 7 call notes + MCP Tech Guide. Authored by Chandhana Padmanabhan. Ready for Eric review and P&E share.
