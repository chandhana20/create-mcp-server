# Lab — Build a Supervisor that uses the Genie space (10 min)

> Hour 2 micro-lab. Each attendee runs this in VS Code with AI Dev Kit loaded.

## What we build

```
                      ┌─────────────────────┐
   user question  ───▶│  Supervisor agent   │
                      │  (LLM-as-router)    │
                      └──────────┬──────────┘
                                 │
            ┌────────────────────┼─────────────────────┐
            ▼                    ▼                     ▼
      ┌──────────┐        ┌─────────────┐       ┌─────────────┐
      │ Genie    │        │ KA          │       │ UC function │
      │ space    │        │ (SOP docs)  │       │ run_sql     │
      └──────────┘        └─────────────┘       └─────────────┘
```

The supervisor decides which sub-agent to call based on the question.

## Step 1 — Run the prompt

Open Claude Code (or Cursor) in your project folder. Paste **Recipe 3** from
`01_prompt_recipes.md`. Confirm any mutating actions when the agent asks.

Expected output:
- A new MAS tile in `agent-bricks` named `intel-corp-planning-supervisor`
- A serving endpoint URL like `https://<workspace>/serving-endpoints/intel-corp-planning-supervisor/invocations`

## Step 2 — Verify routing

In the AI Playground (or via the endpoint URL), ask:

| Question | Should route to | Why |
|---|---|---|
| "What's our unfulfilled DCAI demand for Q3 2026?" | Genie | Numeric, structured |
| "What's our process for escalating supply shortfalls?" | KA | Process / SOP |
| "Show me a top-10 list of fabs by capacity utilization" | Genie | Numeric |
| "Run this SQL: SELECT COUNT(*) FROM mv_orders" | run_sql | Explicit SQL |

Watch the trace in MLflow. Each turn should show which sub-agent was picked.

## Step 3 — Edit the supervisor's instructions to fix bad routing

If the supervisor mis-routes (e.g., sends a numeric question to the KA), prompt:

```
Update the supervisor's instructions so that any question containing the
words "unfulfilled", "yield", "variance", "capacity", or "utilization"
is always routed to Agent 1 (Genie). Update via agent-bricks skill.
```

This is the curation loop for supervisors — same idea as the Genie space:
text instructions are the lowest leverage, but useful for tie-breaking.

## Step 4 — Trace + evaluate

```
Using mlflow-evaluation, evaluate the supervisor on these 5 questions:
[paste 5 from above]

Score each on:
- correct_agent_selected (0/1)
- answer_quality (1-5, LLM-as-judge)

Log to /Shared/intel-supervisor-evals.
```

This proves to leadership the supervisor isn't a black box.

## Pitfalls to point out

- **Ambiguous questions hurt routing.** If a user asks "how are we doing?", the supervisor will guess. Add a clarification policy in the supervisor instructions.
- **Tool description quality is the single biggest accuracy lever.** Spend 15 minutes on each agent's description; it's worth more than tweaking the supervisor prompt.
- **Latency stacks.** Supervisor LLM call + sub-agent call + (in Genie's case) SQL execution. Budget ~5–8s for the median question. For sub-second answers, route directly to a verified Genie query.
