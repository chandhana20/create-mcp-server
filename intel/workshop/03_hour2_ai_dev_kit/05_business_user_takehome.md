# Take-home — replay the workshop on your own data

> Hand this to every Intel attendee at the end of the workshop. ~30 min of solo work to recreate the loop on a use case they own.

## What you'll do (5 steps)

1. Pick **one** real Intel use case (small, ≤5 tables)
2. Bring the right people to the table (business SME, data engineer, you)
3. Spin up a Genie space programmatically with **Recipe 1** in `01_prompt_recipes.md`
4. Add metric views + verified queries with **Recipe 2**
5. Run the benchmark in `05_benchmark_eval.py` and log to MLflow

## Acceptance criteria

You're done when:

- [ ] The Genie space is checked into your team's git repo (the prompt that builds it, plus the SQL for the metric views and verified queries)
- [ ] At least 5 verified queries cover the questions your team asks weekly
- [ ] The benchmark notebook runs and reports >70% accuracy
- [ ] A business SME has signed off on the metric definitions
- [ ] The space URL is shared in your team's Slack channel with a "how to use" one-liner

## Common stumbles (and what to do)

| Stumble | What to try |
|---|---|
| "I don't have admin to create a Genie space" | Ask your platform team — there's a pattern for delegated space creation |
| "My data is in a different workspace" | UC catalog sharing — same model as table sharing |
| "Sample questions are too generic" | Ask your business SME for the *exact* question they asked in the last team meeting |
| "Benchmark accuracy is 30%" | You're missing metric views. Don't fix this with text instructions — go back to step 4 |
| "Genie keeps using wrong join keys" | Add a verified query that uses the right join. That's the highest-leverage fix |
| "Business users won't use the URL" | Wrap it in a Supervisor and surface in Slack/Teams — see hour 2 lab 2 |

## Where to ask for help

- **Internal Databricks Slack channel:** *(populate at workshop close)*
- **Office hours:** *(propose weekly with CP + Ram for first 4 weeks post-workshop)*
- **Reference repos:**
  - This workshop's content: `intel/workshop/`
  - Genie Workbench: [databricks-solutions/databricks-genie-workbench](https://github.com/databricks-solutions/databricks-genie-workbench)
  - AI Dev Kit: [databricks/ai-dev-kit](https://github.com/databricks/ai-dev-kit)

## Going further

- **Wire in unstructured docs.** If your Genie answers need policy/SOP context, add a Knowledge Assistant and put both behind a Supervisor (hour 2 lab 2).
- **Expose externally.** Wrap the Supervisor in an MCP server (lab 3) so Claude Desktop, Cursor, or a custom Slack bot can use it.
- **Productionize the optimization loop.** Stand up the Genie Workbench app for systematic curation across all your team's spaces.
