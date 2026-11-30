# Retrieval evaluation

- Dataset: `evaluation/retrieval/policy_queries.json`, 26 queries over `simulator/samples/orders-200-seed-42/policies`
- Store: PostgreSQL, 11 chunks in 6 documents (current versions)
- Models: embedding `BAAI/bge-small-en-v1.5`, reranker `Xenova/ms-marco-MiniLM-L-6-v2`
- Each retriever returns its top 10; a query is missed when recall@3 < 1.

| retriever | recall@3 | MRR | nDCG@3 | recall@5 | missed at 3 |
|---|---|---|---|---|---|
| lexical (full text) | 0.865 | 0.865 | 0.833 | 1.000 | Q08, Q13, Q17, Q22 |
| vector (BAAI/bge-small-en-v1.5) | 0.942 | 0.878 | 0.876 | 1.000 | Q07, Q13, Q15 |
| hybrid (RRF) | 0.923 | 0.843 | 0.839 | 1.000 | Q07, Q08, Q13 |
| hybrid + rerank (Xenova/ms-marco-MiniLM-L-6-v2) | 0.981 | 0.942 | 0.950 | 1.000 | Q04 |
