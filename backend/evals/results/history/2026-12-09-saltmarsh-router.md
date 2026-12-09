# Lumen eval: saltmarsh

- Document: `saltmarsh-annual-report.pdf` (14 structure chunks, top 6 passages per answer)
- Answer model: none (router only, router model qwen3:4b (ollama))
- Embeddings: nomic-embed-text · reranker: Xenova/ms-marco-MiniLM-L-6-v2 · router: model
- Judge: none
- Run: 2026-12-09T08:22:07+00:00, 120 rows (0 failed)
- Vector, Graph: local, Graph: global, Fused: from the earlier run in `evals/results/saltmarsh.json` (2026-12-09T06:46:05+00:00, answer model qwen3:4b (ollama)), not re-run.
- Router only: no new answers. Auto's scores are projected: each question takes the baseline's scores for the strategy the router picked.

Bold marks the best strategy in each column. Evidence recall is the share of the exact evidence phrases found in the passages given to the model; MRR uses the first passage holding any of them.
Faithfulness is the share of the answer's claims the passages support; coverage is the share of the question's key points the answer makes (both graded by the judge model).

## Evidence recall@3

| Strategy | Fact | Multi-hop | Theme | All |
| --- | ---: | ---: | ---: | ---: |
| Auto (projected) | **100%** | 84% | 46% | 77% |
| Vector | **100%** | **93%** | **49%** | **80%** |
| Graph: local | 75% | 84% | 30% | 63% |
| Graph: global | 38% | 68% | 46% | 51% |
| Fused | **100%** | 83% | 39% | 74% |

## Evidence recall@6

| Strategy | Fact | Multi-hop | Theme | All |
| --- | ---: | ---: | ---: | ---: |
| Auto (projected) | **100%** | 94% | 55% | 83% |
| Vector | **100%** | 96% | 60% | 85% |
| Graph: local | 75% | 88% | 50% | 71% |
| Graph: global | 38% | 78% | 55% | 57% |
| Fused | **100%** | **97%** | **62%** | **86%** |

## MRR

| Strategy | Fact | Multi-hop | Theme | All |
| --- | ---: | ---: | ---: | ---: |
| Auto (projected) | **1.00** | **0.94** | **0.72** | **0.89** |
| Vector | **1.00** | **0.94** | 0.65 | 0.86 |
| Graph: local | 0.62 | **0.94** | 0.43 | 0.66 |
| Graph: global | 0.29 | 0.63 | **0.72** | 0.55 |
| Fused | 0.85 | **0.94** | 0.59 | 0.79 |

## Faithfulness

| Strategy | Fact | Multi-hop | Theme | All |
| --- | ---: | ---: | ---: | ---: |
| Auto (projected) | **100%** | **100%** | **100%** | **100%** |
| Vector | **100%** | **100%** | **100%** | **100%** |
| Graph: local | 88% | **100%** | **100%** | 96% |
| Graph: global | 38% | 88% | **100%** | 75% |
| Fused | **100%** | **100%** | **100%** | **100%** |

## Key-point coverage

| Strategy | Fact | Multi-hop | Theme | All |
| --- | ---: | ---: | ---: | ---: |
| Auto (projected) | **100%** | **83%** | **71%** | **85%** |
| Vector | **100%** | 75% | 60% | 78% |
| Graph: local | 75% | **83%** | 68% | 75% |
| Graph: global | 38% | 67% | **71%** | 58% |
| Fused | **100%** | 76% | **71%** | 82% |

## Cost

| Strategy | Median latency | Median input tokens |
| --- | ---: | ---: |
| Auto (router) | 108.6 s | 3,107 |
| Vector | 68.7 s | 1,671 |
| Graph: local | 92.5 s | 3,186 |
| Graph: global | 192.1 s | 4,268 |
| Fused | 83.2 s | 3,198 |

## Router

The router sent 96% of 24 questions to the strategy expected for their type (fact: vector, multi-hop: graph local, theme: graph global). Decided by: model 24.

It classified 96% as their labelled type, hedged 4% as mixed (fused), and sent 0 multi-hop or theme questions to vector search.

| Question type | Routed to | Questions |
| --- | --- | ---: |
| Fact | Vector | 8 |
| Multi-hop | Fused | 1 |
| Multi-hop | Graph: local | 7 |
| Theme | Graph: global | 8 |

Key-point coverage: Auto 85%, best single strategy 82%, oracle (best strategy per question) 95%.

## Note

Run on a MacBook Air M1 with Ollama installed natively, before the eval pinned answer sampling and before Lumen set Ollama's context window (OLLAMA_NUM_CTX). See the README's "After the router change".
