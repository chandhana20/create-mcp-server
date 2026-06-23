# How Glean handles enterprise semantics — and what Genie can learn

> Reference doc, used in `02_hour1_programmatic_genie/07_business_user_lifecycle.md`. Pulled from public Glean docs and 2025/2026 product write-ups.

## Glean architecture in one paragraph

Glean is a per-tenant enterprise search/answering product. Each customer gets:
1. A **semantic search model trained on the company's own language** (products, abbreviations, project codenames), stored inside the customer's VPC.
2. A **knowledge graph** mapping people ↔ projects ↔ documents ↔ tickets ↔ code ↔ activity. This is the connective tissue that resolves ambiguous references and chains hops ("show me docs Sarah wrote about the project Pat is on").
3. A **hybrid retrieval stack** — lexical keyword matching + vector embeddings — feeding an LLM (RAG). The LLM rewrites queries, plans retrieval, and grounds answers in cited results.
4. **Personalized relevance** based on the asker's team, the popularity of files, recency, and click behavior.
5. **Caching** of frequently accessed retrieval results (and, where safe, of LLM responses) for sub-second hot-path answers.

Sources:
- *Glean knowledge graph* — [glean.com/resources/guides/glean-knowledge-graph](https://www.glean.com/resources/guides/glean-knowledge-graph)
- *Why great enterprise search needs a knowledge graph* — [glean.com/blog/enterprise-ai-knowledge-graph](https://www.glean.com/blog/enterprise-ai-knowledge-graph)
- *RAG for LLMs* — [glean.com/blog/rag-for-llms](https://www.glean.com/blog/rag-for-llms)
- *Enterprise search LLM tech* — [glean.com/blog/enterprise-search-llm-tech](https://www.glean.com/blog/enterprise-search-llm-tech)
- *Definitive guide to AI-based enterprise search 2025* — [glean.com/blog/the-definitive-guide-to-ai-based-enterprise-search-for-2025](https://www.glean.com/blog/the-definitive-guide-to-ai-based-enterprise-search-for-2025)
- *Glean uses BigQuery and Google AI* — [cloud.google.com/blog/products/data-analytics/glean-uses-bigquery-and-google-ai-to-enhance-enterprise-search](https://cloud.google.com/blog/products/data-analytics/glean-uses-bigquery-and-google-ai-to-enhance-enterprise-search)

## Mapping Glean → Databricks/Genie

| Glean | Databricks/Genie equivalent | Where in our stack |
|---|---|---|
| Per-tenant semantic model (company vocabulary, synonyms, product names) | UC table + column comments, Genie instructions, table-level synonyms | `dim_*` comments + `04_instructions.py` |
| Enterprise knowledge graph (entities, relationships) | UC catalog graph + foreign-key relationships + Genie's implicit join graph learned from verified queries | UC, plus `03_parametric_sample_queries.py` |
| Hybrid retrieval (lexical + vector) for documents | Verified-query matching (template lookup) + Vector Search index (for unstructured) + Genie's LLM SQL generation | Verified queries + Vector Search where docs are involved |
| Cached / hot retrieval results | Verified parametric queries (`query_id` match), Delta cache, Photon-optimized warehouse | The "verified" lane in routing |
| Personalized ranking | Monitoring tab + feedback loop; not personalized today, but data is captured | `Monitoring` tab + thumbs feedback |
| LLM grounding via cited results | Genie shows the SQL it used + linked rows | Built-in to Genie response |

## What Glean does that Genie does not yet do as cleanly

1. **Personalization.** Glean reranks based on the asker's team and history. Genie spaces are shared but not yet personalized at answer time. Workaround: separate spaces per persona, or pass user context via instructions.
2. **Cross-source unification.** Glean stitches docs, tickets, code, chats. Genie is structured-only. The unified-chat / Supervisor pattern (KA + Genie + Vector Search under one supervisor) is how Databricks gets there.
3. **Cache promotion is automatic in Glean.** Genie requires manual promotion (an SME marks a query as verified). This is intentional for governance — but Intel can automate it: log the most-asked questions weekly and pre-stage candidates for SME review.

## What Genie does that Glean cannot

1. **One-true-number on governed warehouse data.** Glean summarizes from documents — it cannot answer "what is unfulfilled Hyperscaler Xeon 6 demand?" with the canonical number. Genie can.
2. **Metric views as a first-class semantic asset.** Glean has nothing equivalent — their semantic layer is over text, not metrics.
3. **UC governance and audit on every query.** Every Genie SQL execution is in `system.access.audit`. Glean has its own audit but doesn't have data-row-level UC enforcement.

## Blueprint we recommend for Intel (combine the two)

For any sufficiently rich question, the production agent should look like this:

```
Business user question
        │
        ▼
   Supervisor agent  ───────►  Glean (or KA over Confluence/SharePoint)
        │                          for unstructured / policy / SOP context
        ├────────────────►   Genie space (mv_*, verified queries)
        │                          for the structured number
        └────────────────►   Vector Search
                                   for engineering docs / past incident reports
        │
        ▼
   Composed answer with citations from each source
```

The Supervisor is what we build in hour 2.

## Talk-track soundbite for Intel

> *"Glean is the right tool to find the doc. Genie is the right tool to get the number. The mistake is asking either tool to do both — and that's exactly why we build a Supervisor agent that routes between them. The semantic layer in Genie does for structured metrics what Glean's knowledge graph does for documents: it gives the LLM trusted context so the answers are reliable enough to act on."*
