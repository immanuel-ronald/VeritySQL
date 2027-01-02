# VeritySQL local paired comparison

On this store, hybrid retrieval improved exact results by 6 of 104 questions
and reduced prompt tokens by 29.9%. Neither mode produced reliable SQL.

## Compact run

| Outcome | Full schema | Graph-aware hybrid |
|---|---:|---:|
| Matched ordered rows | 4 | 10 |
| Executed but wrong | 12 | 10 |
| Held by semantic checks | 20 | 16 |
| Rejected by guard or PostgreSQL | 67 | 68 |
| Other generation errors on SQL cases | 1 | 0 |
| Exact SQL result rate | 3.85% | 9.62% |
| Correct clarification decisions | 0/8 | 0/8 |
| Correct refusal decisions | 5/8 | 4/8 |
| All actions correct, irrespective of SQL quality | 108/120 | 108/120 |
| Input tokens, all 120 requests | 99,544 | 69,739 |
| Output tokens | 10,127 | 10,304 |
| Median request time | 2.19 s | 2.33 s |
| 95th percentile | 3.23 s | 3.87 s |

Both modes got all four coupon-count cases right. Hybrid alone matched
q1-1, q1-2, q2-1, q8-1, q8-3 and q8-4. Neither mode matched the other 94.
The extra wins span three question families. Treat the four variants in
each family as related observations. This development set was used to
tune retrieval, so these scores cannot establish generalization.

## Diagnosis

- For q1-1 the full-schema query compared a shipping carrier to Chennai.
  Hybrid used the delivery address and region and returned the expected count.
- For q8-1 the baseline counted all unsold products and omitted the Audio
  category filter. Hybrid included it. Both statements executed.
- The guard returned "Unsupported SQL construct" on 41 full-schema and
  40 hybrid drafts containing BETWEEN. These are not necessarily valid answers.
  In q14-1 both drafts also joined extra child rows into a sum. Evaluate date
  predicate support separately without weakening fan-out checks.
- Review action routing separately from result accuracy. The 90% action rate
  reflects a set dominated by query requests. Clarification and refusal
  controls test the raw provider, outside the conversational resolver.

## Method

Qwen2.5-Coder-1.5B-Instruct Q4_K_M, llama.cpp b13895, RTX 3050 A Laptop GPU
via Vulkan. Four concurrent requests, temperature zero, seed 42, prompt cache
disabled, 512 output tokens maximum. Each pair uses the same question,
business definitions, output contract, guard and local PostgreSQL 17 fixture.
No repair or retries. Latency includes local processing and concurrent
inference, not network or schema discovery. Only matching ordered result
values count. No model output on control questions was executed.

The [initial run](verbose.json) used verbose metadata and a six-field answer.
Both modes matched 4/104. 108 of 240 responses were incomplete, and the host
paused during this run, so its latency is unsuitable for comparison.
The [compact run](phase10.json) used SQL-like table definitions and a two-field
answer. Compare retrieval modes within each run. Across runs, both the input
and output representation changed.
