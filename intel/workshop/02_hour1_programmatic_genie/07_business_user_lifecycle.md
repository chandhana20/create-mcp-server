# Genie Workshop — Business Users, Semantic Layer, Sharing & Question Routing

> Companion talk-track for hour 1 of the Intel workshop. The technical hands-on lives in notebooks 01–06. This file is the *people + process* story we tell around them.

---

## 1. The theory: why business users have to be in the workshop

Genie spaces fail when they're built by data engineers in isolation. The thing that makes a Genie space work — the **semantic layer** — is fundamentally a *business* artifact:

| Semantic asset | Who actually knows the right answer |
|---|---|
| What "unfulfilled demand" means | Supply chain analyst, not the data engineer |
| Which BU owns Gaudi 3 | DCAI product manager |
| Whether "Q2" is fiscal or calendar | Finance |
| What "next 4 quarters" defaults to | Planning lead |
| Synonyms ("orders" vs "bookings" vs "POs") | Whoever runs the Monday review |

**Rule of thumb we tell every customer:** if a business user can't sit in the workshop room, you do not have the inputs to build a Genie space they will trust. Build it with them, not for them.

### Roles in the workshop room (RACI)

| Role | What they do during the workshop | What they do after |
|---|---|---|
| **Business SME / domain owner** (e.g., supply chain analyst) | Provide definitions, decide canonical metrics, validate every benchmark answer | Owns the verified query + instruction set |
| **Data engineer / analytics engineer** | Wires tables, builds metric views in SQL, sets up CI for the space | Maintains UC objects + permissions |
| **Genie space owner** (often analytics engineer) | Runs the benchmark, prioritizes curation work | Triages monitoring tab, ramps up new verified queries |
| **Data platform / governance** | Sets warehouse, sets UC grants, signs off on prod | Audit trail |
| **Executive sponsor** | Picks the use case, defines the success metric | Reviews the benchmark accuracy each cycle |

If any of these is missing, expect to repeat the workshop with that person later.

---

## 2. Building the semantic layer — programmatic, business-led, enablement-first

The semantic layer has three layers, each higher-leverage than the next. We program every one in this hour, but each one is **business-led**:

### Layer 1 — UC Metric Views (`mv_*`)

> *"What does revenue mean here? Once."*

- Defined in YAML/SQL (`02_metric_views.sql`), checked into git, versioned in UC
- Business SME decides the *measure formula* (`unfulfilled_units = ordered - fulfilled`); engineer types it in
- Reusable across Genie, AI/BI dashboards, and any SQL client
- This is the only layer that solves "five analysts, five answers" → one canonical number

**Enablement asset:** the metric view file is the contract between business and data. Review it together every quarter.

### Layer 2 — Verified parametric queries

> *"Here's the canonical way to answer a class of question."*

- Written in `03_parametric_sample_queries.py`
- Each one has a `:param` so a single template handles many phrasings
- Marked as **certified** so Genie treats them as ground truth
- These are the *proven* answers — when business validates one, it goes here

**Enablement asset:** the verified query repository is the company's "playbook" of trusted analyses. New verified queries should be approved by the SME, then committed to git.

### Layer 3 — Instructions (last resort)

> *"Things SQL can't capture: glossary, units, defaults, when to ask for clarification."*

- Short, written by the SME, polished by the engineer
- Don't use this to fix joins or metrics — that belongs upstream

---

## 3. Sharing — how Genie makes business users self-serve

Three sharing patterns Intel teams should know:

### A. Direct space sharing
- `GRANT CAN USE ON GENIE SPACE x TO group`
- Inherits UC permissions on underlying tables — users only see what they're allowed to see
- One URL → drop in Slack, drop in a doc, embed in a Confluence page

### B. AI/BI Dashboard with embedded Genie
- Pin the curated chart, let users ask follow-ups in the Genie panel
- Best for execs who want one canonical view + the ability to drill in

### C. Genie as a tool (agent, MCP, app)
- Genie space → tool inside a Supervisor / KA / Custom MCP server (we cover in hour 2)
- Now the business user is using Slack, Teams, or a custom Intel app — the Genie space is invisible plumbing

> **Talking point for Intel's 200-workspace question:** the Genie space lives in one workspace; the *URL* is shareable, the *MCP endpoint* is HTTPS. UC handles cross-workspace identity. There is no "deploy in 200 workspaces" requirement.

---

## 4. The question routing decision: cached / metric / authored / escalate

When a business user asks a complex new question (e.g. *"if DCAI demand grows 20% next quarter, which fabs hit oversubscription, and which Hyperscalers get hit by shortfall first?"*), four things can happen:

```
                     Business user question
                                │
                ┌───────────────┼────────────────┐
                ▼               ▼                ▼
    Verified Query?     Uses Metric Views?    Novel Question?
       (sub-second        (Genie composes      (Genie authors
        match on          MEASURE() calls       fresh SQL on
        template)          on mv_*)              base tables)
       HIGH TRUST          HIGH TRUST            MEDIUM TRUST
              \                 │                /
               \                ▼               /
                ▶─────  Answer + show SQL  ─────◀
                                │
                                ▼
                  Business user verifies / thumbs up
                                │
                       ┌────────┴────────┐
                       ▼                 ▼
            Save as verified query   Reject — escalate
            (promotes to cache)        to analyst
```

### How to decide which lane a question goes into

The classifier in `06_before_after_demo.py` does this automatically. The heuristic:

1. **Verified Query** — Genie's response includes a `query_id` (matched a certified template). Sub-second SQL planning. Use this for routine ops/exec questions.
2. **Metric View** — The generated SQL touches `mv_*`. Trustworthy because the metric definitions are governed. Use for novel questions inside known dimensions.
3. **Genie-authored SQL** — Fresh SQL against `fact_*`. Show the SQL prominently. Don't auto-act on the answer; have a human review.
4. **Escalate** — Genie asked a clarification question, returned no SQL, or confidence is low. Route to a Slack channel staffed by analysts.

### When does it become a "cached layer" entry?

The promotion path:

```
authored SQL  ──[business user thumbs up + SME review]──▶  parametric verified query
verified query  ──[3+ months stable, materialized]──▶  metric view materialization
```

Two heuristics for the workshop:

- *"This question gets asked >3x a week"* → make it a verified query
- *"This metric appears in >2 dashboards or >2 verified queries"* → promote to metric view + materialize

---

## 5. Comparison: how Glean does it (and what we borrow)

Glean is the dominant **enterprise semantic search** product. Their answer-quality story is built on three things, each of which has a Databricks analogue:

| Glean concept | What it does | Databricks/Genie analogue |
|---|---|---|
| **Per-tenant semantic model** trained on company language, abbreviations, products | Lets the LLM resolve "Q2 PR" → "Q2 product release" | UC table/column comments + Genie instructions + synonyms |
| **Enterprise Knowledge Graph** mapping projects, customers, teams, tickets | Resolves entity references and joins ambiguous queries | UC catalog + foreign keys + the *implicit* graph the Genie space learns from sample queries |
| **Hybrid retrieval** — vector embeddings + lexical matching + ranking | Finds the right *document* before the LLM answers | For Genie this maps to: verified-query matching (lexical + embedding) → metric-view retrieval → fallback to authored SQL |
| **Personalized relevance signals** (popularity, recency, team) | Re-ranks results by who's asking | Genie monitoring tab + thumbs feedback (groundwork for personalization, not yet personalized in the same way) |
| **Caching frequently-accessed answers** | Sub-second reuse for common queries | Verified parametric queries + (in 2026) result-cache on the SQL warehouse |

**Where Glean and Genie diverge** — and why this matters for Intel:

- Glean operates on **unstructured documents**. It's the right tool for "find me the Q2 strategy doc" or "what did Pat Gelsinger say about Foundry on the last earnings call?"
- Genie operates on **governed structured data** in UC. It's the right tool for "what's our unfulfilled DCAI demand?" — questions where there is *one true number* and it must come from the warehouse, not from a doc summary.
- Many Intel use cases need both. The right pattern is a **Supervisor agent** (we build one in hour 2) that routes to Glean for unstructured retrieval and to Genie for structured data — the Supervisor then composes the answer.

**What we borrow from Glean's playbook:**

1. *Build a per-tenant semantic model.* In Databricks, that's the metric views + instructions + verified queries — checked into git per business domain.
2. *Cache the high-volume questions.* In Genie, that's verified parametric queries with `query_id`. Promote anything asked >3x/week.
3. *Surface signals back to the system.* Genie's monitoring tab + thumbs feedback is the loop. Make sure someone actually reads it weekly.

---

## 6. Enablement checklist for Intel teams (post-workshop)

Each Genie space owner should be able to check every box:

- [ ] At least one **business SME** is named owner of the metric definitions
- [ ] Metric views (`mv_*`) live in git with PR review by the SME
- [ ] At least 5 verified parametric queries cover the top recurring questions
- [ ] A benchmark notebook (`05_benchmark_eval.py`) exists for this space and runs on a schedule
- [ ] MLflow experiment exists; accuracy lift is logged with every change
- [ ] Monitoring tab is reviewed weekly; thumbs-down questions get triaged
- [ ] Sharing pattern is decided: direct space, dashboard, or agent tool — and documented
- [ ] Escalation path is wired (Slack channel or queue) for "I asked Genie and it was wrong"

This is the artifact we hand them at the end of hour 1.
