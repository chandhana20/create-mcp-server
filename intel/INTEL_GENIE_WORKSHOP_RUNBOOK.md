# Intel Products — Genie + AgentBricks + Apps Workshop

- **Format:** 2 hrs, hands-on, mixed external audience
- **Env:** e2-demo-west (AWS) `o=2556758628403379`
- **Scenario:** Intel semiconductor corp-planning — BUs CCG/DCAI/NEX, span 2024-01→2026-03
- **Arc:** build 1 Genie space → tune with evals → Supervisor (MAS) over {your space + Supply Chain golden} → Streamlit app
- **Approach A:** reuse golden as the 2nd genie so everyone finishes in 2 hrs

## Outcomes

1. Build a governed Genie space over metric views from a Genie Code prompt.
2. Tune it via Genie Workbench evals — read failures, apply levers, 40%→90%.
3. Create a MAS that routes across 2 spaces + decomposes a cross-domain question.
4. Deploy a Streamlit chat app on the supervisor endpoint.

## Architecture

```
Streamlit app → Supervisor (MAS) → { participant space (Sales|Finance) , Supply Chain golden }
                                         → mv_* metric views + gold_* → synthetic bronze→silver→gold
```

| Layer | State at start |
|---|---|
| Synthetic data, 13 `mv_*` views, dashboards | pre-built |
| Supply Chain golden space (19 benchmarks) | pre-built — template + 2nd genie |
| Genie Workbench (IQ scan + Auto-Optimize) | prereq, deploy first |
| Participant space / Supervisor / App | built live |

**Metric views** — Sales: `mv_sales`, `mv_demand_forecast`, `mv_channel`. Finance: `mv_pnl`, `mv_plan_variance`, `mv_cost_variance`, `mv_opex`. Supply Chain: `mv_yield`, `mv_capacity`, `mv_fulfillment`, `mv_inventory`, `mv_supplier_otd`, `mv_supply_chain_overview`.

**Seeded storyline (supervisor payoff):** DCAI demand spike → capacity overload → backlog; CCG yield dip (Core Ultra 9 285, ~-6.1pp vs 90% target) → margin miss.

## 3 tuning levers

1. **Answer-shape** — superlative Qs → `LIMIT 1`, only the named column.
2. **Cross-subject** — answer from one conformed `*_overview` view, never join metric views.
3. **Grain** — when a view can't serve the grain, steer to the raw path.

## Prereqs (hard blockers = 1–4, 8)

| # | Item | Status |
|---|---|---|
| 1 | Data + 13 `mv_*` on e2-demo-west under a known `catalog.schema` | ⚠ confirm |
| 2 | Genie Code prompts re-pointed to that catalog | ⚠ |
| 3 | Genie Workbench deployed + reachable | ⚠ |
| 4 | Supply Chain golden space shared (read) | ⚠ |
| 5 | Orientation dashboards (Schema Map ✅ + BU overviews + storyline tile) | ⚠ |
| 6 | Seed ground-truth fallback for Sales/Finance (5–8 Q→SQL each) | ⚠ |
| 7 | Streamlit app template (chat → endpoint via env var) | ⚠ |
| 8 | Per-user: login, serverless warehouse, Genie/AgentBricks/Apps entitlements | ⚠ |
| 9 | Golden benchmark fixture hardcodes old catalog — parameterize | ⚠ |

## Agenda (120 min)

| Time | Block | Participants |
|---|---|---|
| 0:00–0:10 | Orient | dashboards + dims; pick Sales or Finance |
| 0:10–0:20 | Golden tour + live demo | walk golden; facilitator replays gt08 "extra rows" fix |
| 0:20–0:45 | Build v1 (Genie Code) | paste build prompt (§prompts) → scaffold over `mv_*` |
| 0:45–1:05 | Baseline + tune (Workbench) | IQ scan → benchmark = "40%" → apply levers 1–2 → re-run |
| 1:05–1:10 | Break | |
| 1:10–1:35 | Supervisor (MAS) | MAS over {your space + golden}; ask storyline question |
| 1:35–2:00 | App + share-out | Streamlit → supervisor; report before→after accuracy |

**Compression valves:** pre-load ground truth, cap tune at 2 iters, deploy app from template + swap endpoint.

## Genie Code prompts

> Swap `<CATALOG>.<SCHEMA>` for e2-demo-west before printing (origin: `serverless_pjv2uu_catalog.intel_workshop`).

### Build v1 — Sales & Marketing
```
Create a Genie space titled "Intel Workshop - Sales & Marketing (my build)" for Intel Products demand & bookings analytics.

Ground it ONLY on these governed metric views (no bronze/fact tables; query measures with MEASURE()):
- <CATALOG>.<SCHEMA>.mv_sales
- <CATALOG>.<SCHEMA>.mv_demand_forecast
- <CATALOG>.<SCHEMA>.mv_channel
Use each view's existing Unity Catalog column comments as the field descriptions. For exact measure/dimension names, read the Schema Map / data dictionary for this schema.

Instructions to include:
- Serves Intel Products across BUs CCG / DCAI / NEX, segments (Client OEM, Server OEM, Hyperscaler, Distribution, Comms) and regions. Monthly grain via period_month; data spans 2024-01 to 2026-03; report the most recent period unless asked.
- All sources are metric views - always use MEASURE(<measure>) and GROUP BY the dimensions; never SUM()/AVG() a measure yourself, and never wrap a dimension in MEASURE().
- Answer shape: for singular/superlative questions (which, the most/highest/lowest, top) return exactly ONE row (LIMIT 1) and only the column(s) asked; for by-month/by-BU/by-segment questions return one row per group; keep outputs minimal.
- Definitions: unfulfilled demand = ordered - shipped; ASP = realized average selling price; forecast bias = (forecast - actual)/actual; weeks of inventory = channel inventory / avg weekly sell-through.

Add these as example question -> SQL pairs:
- Which segments/products have the highest unfulfilled demand?
- What are the demand signals for the next 2-4 quarters? (forecast vs actual + bias by product)
- Where is channel inventory building? (weeks-of-inventory by distributor/product)
- Book-to-bill by BU for the latest quarter

Sample (starter) questions for the UI: the four above, phrased for one click.

When built, run it against my benchmark questions and report the accuracy.
```

### Build v1 — Finance
```
Create a Genie space titled "Intel Workshop - Finance (my build)" for Intel Products P&L & corp-planning analytics.

Ground it ONLY on these governed metric views (no bronze/fact tables; query measures with MEASURE()):
- <CATALOG>.<SCHEMA>.mv_pnl
- <CATALOG>.<SCHEMA>.mv_plan_variance
- <CATALOG>.<SCHEMA>.mv_cost_variance
- <CATALOG>.<SCHEMA>.mv_opex
Use each view's existing Unity Catalog column comments as the field descriptions. For exact measure/dimension names, read the Schema Map / data dictionary for this schema.

Instructions to include:
- Serves Intel Products across BUs CCG / DCAI / NEX, products and regions. Monthly grain via period_month; data spans 2024-01 to 2026-03; report the most recent period unless asked.
- All sources are metric views - always use MEASURE(<measure>) and GROUP BY the dimensions; never SUM()/AVG() a measure yourself, and never wrap a dimension in MEASURE().
- Answer shape: for singular/superlative questions (which, the most/highest/lowest, top) return exactly ONE row (LIMIT 1) and only the column(s) asked; for by-month/by-BU/by-product questions return one row per group; keep outputs minimal.
- Definitions: gross margin % = gross margin / revenue; plan-vs-actual variance = actual - plan (and as % of plan); cost/PPV variance = (actual unit cost - standard) * units; opex vs budget = actual - budget.

Add these as example question -> SQL pairs:
- Which BUs/products are missing gross-margin plan?
- What is the cost variance on the new client node (Core Ultra 9 285)?
- Revenue variance vs plan by quarter
- Opex vs budget by function for the latest quarter

Sample (starter) questions for the UI: the four above, phrased for one click.

When built, run it against my benchmark questions and report the accuracy.
```

### Tune
```
Benchmark scored N%. For each FAILED question, show me Genie's generated SQL vs the ground-truth result and the judge's reason code. Then propose instruction/example fixes - especially:
- Answer shape (too many rows / extra columns -> add a LIMIT 1 / named-column instruction or example).
- Which metric view to use (wrong/empty result -> steer to the right view; for cross-subject, never join metric views - use a conformed *_overview view).
Apply the fixes and re-run the benchmark; report the new accuracy. Repeat until accuracy plateaus.
```

### Supervisor baseline
```
You coordinate Genie spaces for Intel Products corp planning. Route each question to the space whose
domain matches; decompose cross-domain questions and combine the answers; respect each space's Unity
Catalog permissions.

Spaces:
- Supply Chain (golden): yield/binning, capacity, inventory/DOI, backlog, supplier OTD.
- <Sales | Finance> (participant): <bookings/demand/channel | revenue/margin/plan-variance>.

Routing examples:
- yield / binning / capacity / backlog -> Supply Chain
- margin / plan-vs-actual / cost variance / opex -> Finance
- ASP / bookings / unfulfilled demand / channel inventory -> Sales
- "connect the DCAI demand spike to the gross-margin miss" -> decompose across Supply Chain + Sales + Finance, combine.
```

## Tools

- Genie spaces: Genie Code (prompt-driven); programmatic via `manage_genie`.
- Eval: Genie Workbench (`github.com/databricks-solutions/databricks-genie-workbench`).
- Supervisor: AgentBricks MAS via `manage_mas`; pattern `RamVegiraju/databricks-samples .../ManagedSupervisor`.
- App: Databricks Apps, Streamlit → supervisor endpoint.

## Contingencies

- Sales/Finance have no `*_overview` view yet → instruct "don't join metric views"; keep cross-subject at the supervisor.
- No validated Sales/Finance ground truth → ship seed fallback.
- Workbench unreachable → fall back to eval harness (same loop).
- Don't cut orientation dashboards (biggest mixed-audience de-risk).
