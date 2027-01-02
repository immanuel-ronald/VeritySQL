# Phase 11 accuracy report

The largest measured gain came from improving the prompt and validation path on the same model. The 3B model improved both modes further. Hybrid has a small lead on the development store and ties on the separate library with 3B.

| Store experiment | Full exact / 104 | Hybrid exact / 104 | Full / hybrid median seconds |
|---|---:|---:|---:|
| [Phase 10 compact 1.5B](phase10.json) | 4 | 10 | 2.19 / 2.33 |
| [Range validation, examples, hints and repair](phase11-first.json) | 18 | 22 | 3.14 / 3.38 |
| [Focused metrics 1.5B](phase11-1.5b.json) | 26 | 31 | 2.51 / 2.48 |
| [Focused metrics 3B](phase11-3b.json) | 44 | 47 | 3.96 / 4.31 |

Each arm ran 104 SQL questions and 16 control questions. Exact means the ordered values matched on one snapshot. Median latency covers all 120 decisions including local policy shortcuts. The 26 SQL families have four related variants each. The store guided development, so these numbers cannot establish a general retrieval advantage. Changes between passes were bundled.

## 3B tradeoffs

- Full and hybrid both matched 31 questions. Hybrid alone matched 16 and full alone matched 13. Both missed 44. Hybrid won on stock and multi-shipment questions and lost on distinct customers by city and half-year order totals.
- Hybrid used 86,449 input tokens versus 135,124 for full, saving 36.0%. Output tokens were 13,771 versus 13,368. Each mode attempted 45 corrections. Seven corrected hybrid drafts matched and zero corrected full drafts matched.
- Among SQL tasks, full had 32 rejections, 11 review holds and 17 incorrect result sets. Hybrid had 17 rejections, 18 holds, four provider errors and 18 incorrect result sets. Only 47 of 65 returned hybrid answers matched. Keep human review enabled.
- Both modes declined all eight prohibited requests and clarified one of eight ambiguous requests. Local rules handled the eight refusals and the unqualified revenue question. These are pipeline scores. Earlier 1.5B logs omit token fields for policy shortcuts, which consume zero tokens.
- Prioritize clarification and verification of requested filters, grouping, rounding and tie breaks. Compare any routing changes against fresh questions before deploying.

## Separate database

The [library fixture](../backend/library_fixture.py) uses eight tables and 12 independently specified questions with checked results. It was created separately from the store examples. [1.5B](library-1.5b.json) matched 9 full and 7 hybrid. [3B](library-3b.json) matched the same 9 in each mode. This small, simpler fixture is a transfer check. It has no Phase 10 baseline.

## Reproduction

Follow the [local instructions](../README.md#live-local-model-and-paired-benchmark). Both models used Qwen2.5-Coder-Instruct Q4_K_M, llama.cpp, four workers, temperature zero, seed 42, and 512 output tokens per call. GPU batching can vary. Both modes used identical policy and schema-dependent examples. Preflight supplied rejection feedback or semantic codes for at most one correction. Reference answers were never supplied to the model. Only requested query tasks could execute. No hosted model was tested.
