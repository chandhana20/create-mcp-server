# Intel Workshop — Living Context

> Source of truth for Intel Databricks workshop planning. Append everything new here as it comes through (Slack, calls, Drive). Other files in this directory build off this context.

---

## 1. Workshop snapshot

- **Engagement:** Intel — Databricks Genie + Agents enablement workshop
- **Format:** Virtual (full day, with 2hr hands-on lab)
- **Audience:** Intel team that has already done initial Genie Space, Supervisor (MAS), and Knowledge Assistant (KA) setup. Mix of data engineers / analysts / SMEs (final audience confirmation pending — Eric tracking).
- **Intel data access:** Strict. Test dataset previously was their support tickets. **Goal: push to use real Intel datasets in hour 2 hands-on (volunteer screen-share pattern, similar to how we ran NVIDIA).**
- **GitHub access:** Chandhana's Intel GitHub access still pending approval. Confirmed users will be in **VS Code** during the workshop.
- **Date:** TBD (target — see agenda doc)
- **Drive folder:** `intel/` under master Drive — `15J4v0oYVOHIUrW62S1Vv63ikSjGJ2qlA`. Contains:
  - "Intel - Workshop" agenda doc (`1sOTWtg5xFWX4Bv3p1dS0HuC9zKvtgn_rimIdmf8k5gs`)
  - Eric / CP call notes (Apr 7) — `1W-Aif0f8Ej4BigP-aV_wF3jxS8mhF6n2MMOEdMVUhIM`
  - "MCP on Databricks — Intel Technical Guide" (Mar 17 demo writeup) — `1TkphmR50guemcLnN-Fm1Dy6ODt_0GeyNeQTckQOd4vA`

---

## 2. Full-day agenda (from doc)

| Time | Topic | Lead |
|---|---|---|
| 09:00–09:15 | Welcome, intros, objectives | Databricks |
| 09:15–10:45 | Review Intel Genie use case + architecture (whiteboarding) — Business case, current Genie/OneChat/Agents dev process, access patterns (UI, API), evals & benchmarking | Joint, **Intel leads — 2-3 use cases volunteered** |
| 10:45–11:00 | Break | — |
| 11:00–12:00 | **Genie / OneChat / Agents Best Practices** — overview, setup, optimization, eval, benchmarks, refinement, prod & deployment | Databricks (CP / Ram) |
| 12:00–12:30 | Lunch | — |
| 12:30–14:30 | **Hands-on: Corp Planning (Supply/Demand) Genie build** — manually + via GitHub Copilot/AI Dev Kit, productionalize | Databricks-led, Intel hands-on |
| 14:30–15:00 | Next steps & recommendations | Joint |

---

## 3. Hour-by-hour plan for the 2hr hands-on (CP-owned content)

**Split (CP + Ram, agreed in Slack):**

- **Hour 1 (CP) — Programmatic Genie + Optimization** — `12:30–13:30`
  - Walk through how to build/iterate Genie programmatically AND via UI
  - Programmatically create + tune a Genie space on the synthetic core-planning dataset
  - Heavy focus on the **semantic layer**: metric views, SQL parametric sample queries, instructions
  - Set benchmark questions, run accuracy evals, iterate
  - Demo Genie Workbench (open-source Solutions repo) for systematic optimization
  - Show how Genie hooks into agents (Supervisor) and MCP

- **Hour 2 (Ram, CP supports) — AI Dev Kit + GitHub Copilot in VS Code** — `13:30–14:30`
  - Set up AI Dev Kit, install skills
  - Use prompts to build Genie / KA / Supervisor end-to-end
  - **Stretch goal:** volunteer screen-shares Intel-real dataset, we help them prompt-build a prototype live
  - Small exercises:
    1. Wire a Genie space as a tool inside a Supervisor agent
    2. Custom MCP server bundling Genie + UC functions
    3. Connect external MCP agent (Claude Desktop / Cursor) to the same MCP server

---

## 4. Key Intel sample questions (use to drive demo + benchmark set)

From the agenda doc — Intel pre-shared examples for the corp planning use case:

1. *Which products are experiencing the largest **yield or binning variances from forecast**?*
2. *Which customer segments or products have the **highest unfulfilled demand**?*
3. *What demand signals are we seeing for the **next 2–4 quarters** — are there identified trends or extrapolations, and how is this reflected in **capacity loading by BU over time**?*

These are the **3 anchor benchmark questions**. Synthetic dataset (see `01_synthetic_data/`) is built so each of these has a defensible numeric answer we can grade against.

---

## 5. Asks back to Eric / Intel (from Slack)

- [ ] Existing architecture diagrams for current Intel Genie use cases (any of them) — pre-share so we can reference live
- [ ] Total user count for the workshop
- [ ] Specific questions Intel wants addressed
- [ ] Who their **business partners / end users** are (to ground "who is this Genie for")
- [ ] Push to allow **real Intel dataset** in hour 2 (volunteer screen-share)
- [ ] Confirm IDE — VS Code confirmed; will GitHub Copilot be available, or fallback to Claude Code?

---

## 6. Reference material we've pulled in

Local copies / extracts in `references/`:

- **Genie public docs best practices** — start small (≤5 tables), domain-expert authored, SQL expressions over text instructions, certified sample queries, clarification prompts, monitoring tab. ([docs.databricks.com/aws/en/genie/best-practices](https://docs.databricks.com/aws/en/genie/best-practices))
- **Genie Conversation API** — start-conversation, poll messages, retrieve query-result, follow-ups, 5,000-row limit, ~5 QPM free tier, exponential backoff. ([docs.databricks.com/aws/en/genie/conversation-api](https://docs.databricks.com/aws/en/genie/conversation-api))
- **Genie Workbench (databricks-solutions/databricks-genie-workbench)** — FastAPI + React Databricks App. Three capabilities: (1) agent-driven space creation, (2) 0–100 quality scoring on best-practice rubric, (3) benchmark-driven optimization loop with MLflow lift tracking. Uses Lakebase for versioning + Lakeflow Job DAG for the optimization pipeline. We'll demo it as the "production" path for Genie tuning.
- **Internal Genie best practices doc (GM POC)** — `1jT8FuCaAyyrdmo-3P-XRLB1y_P0HHKgozUjpMFOpOVU`. When Genie / when not, GenieOps, pricing.
- **UC Business Semantics pitch deck (go/pitchsemantics)** — `1i24XXuLu_lcRmoUKniI25oOZRnXPAJes-1i2_q3CXCY`. Metric views, measures vs dimensions, MEASURE() function, materializations, 2026 roadmap (verified queries GA, instructions GA, semantic models in private preview).
- **AI Dev Day labs (chandhana20/ai-dev-day)** — `labs/02-genie-setup.md` baseline for the Genie lab; `labs/08-ai-dev-kit-skills.md` for the skills story. Use as scaffolding for the Intel labs.

---

## 7. The narrative arc (what the audience leaves with)

By 14:30 the Intel team should be able to answer "yes" to all of these:

1. Can I **programmatically create a Genie space** and check it into git?
2. Do I know the **right semantic layer pieces** to add (metric views, parametric SQL queries, instructions) and **why each one moves accuracy**?
3. Can I run a **benchmark** and **measure accuracy lift** when I make a change?
4. Can I plug a Genie space into a **Supervisor agent** and into an **MCP server**, and reach it from outside Databricks (Claude Desktop / Cursor)?
5. Do I know the **AI Dev Kit skills** that automate steps 1–4 from a single prompt?

---

## 8. Open decisions / TODO for CP+Ram prep

- [ ] **Synthetic dataset** — `01_synthetic_data/` (CP) — Intel-flavored corp planning: products / customers / fabs / demand forecast / orders / supply plan / yield / capacity. Anchor benchmark answers to this data.
- [ ] **Hour 1 notebooks** — `02_hour1_programmatic_genie/` (CP)
  - Programmatic create Genie via SDK
  - Metric views (revenue/units/yield) wired into the Genie space
  - Parametric SQL queries
  - Instructions (text + SQL)
  - Benchmark + accuracy harness
  - Genie Workbench walkthrough
- [ ] **Hour 2 lab guides** — `03_hour2_ai_dev_kit/` (Ram primary, CP support)
  - AI Dev Kit + skills install in VS Code
  - Prompt recipes to spin up Genie / KA / Supervisor
  - MCP server exercise (custom MCP wrapping Genie + UC funcs — reuse `intel_mcp_demo` work)
  - External MCP agent (Claude Desktop) config
- [ ] Excalidraw board for hour 2 architecture whiteboarding (if used live)
- [ ] **Decide:** are we running on `e2-demo-field-eng` Databricks workspace or an Intel-owned workspace? Affects dataset location and Genie space ownership.

---

## 9. Workshop principle: business users + semantic layer = the *whole* enablement story

(Added 2026-04-29)

A Genie workshop that doesn't have business users in the room produces a Genie space they don't trust. Two non-negotiables we build into the agenda and materials:

1. **Business users in the room.** SMEs are the only people who can validate metric definitions, glossary, and benchmark answers. Without them, hour 1 is theatre. RACI and onboarding asks live in `02_hour1_programmatic_genie/07_business_user_lifecycle.md`.
2. **Semantic layer is enablement #1.** Metric views → verified parametric queries → instructions, in that order of leverage. This is the "before vs after" demo (`02_hour1_programmatic_genie/06_before_after_demo.py`) — same questions, same data, dramatic accuracy delta once trusted assets exist.

Coupled with:

- **Question routing** — when a business user asks a complex new question, classify it: verified query → metric view → Genie-authored SQL → escalate. Promotion path: thumbs-up on authored SQL → SME-reviewed verified query → (eventually) materialized metric view. Diagram + heuristic in `07_business_user_lifecycle.md` §4.
- **Glean comparison** — `references/glean_comparison.md`. Glean's per-tenant semantic model + knowledge graph + caching maps cleanly onto Genie metric views + UC graph + verified queries. The combined agent (Supervisor: Glean + Genie + VS) is what we build in hour 2.

## 10. Change log

- **2026-04-28** — Initial scaffold created. Agenda parsed, Drive checked, references downloaded, three benchmark questions locked.
- **2026-04-29** — Hour 1 content built (synthetic data, programmatic create, metric views, verified parametric queries, instructions, benchmark+MLflow, before/after demo). Business-user lifecycle doc and Glean comparison reference added per CP follow-ups.
