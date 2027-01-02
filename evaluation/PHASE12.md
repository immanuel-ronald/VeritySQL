# Phase 12 planning benchmark

[Fresh set](fresh.json) contains 24 SQL questions, three clarification requests and three refusal controls on the existing synthetic store. The questions were written for this experiment before planner implementation. They include simpler tasks than Phase 11. These percentages cannot be compared directly to that development set.

| Qwen Coder | Full | Hybrid | Planner first pass | Planner after ranking fix |
|---|---:|---:|---:|---:|
| 1.5B | [17](fresh-controls-1.5b.json) | 16 | [20](first-fresh-planned-1.5b.json) | [20](fresh-planned-1.5b.json) |
| 3B | [17](fresh-controls-3b.json) | 20 | [20](first-fresh-planned-3b.json) | [21](fresh-planned-3b.json) |

All counts above are exact ordered results out of 24. Full and hybrid each handled 4/6 controls correctly. Both planners handled 6/6. The first pass is the fresh comparison. After inspecting results, a unit test exposed missing recognition of ranking questions beginning with 'which three'. The rerun includes that fix. A single question changes accuracy by 4.2 percentage points. Use a new blinded set for confirmation.

The final 1.5B planner rejected four drafts. The final 3B planner rejected one, held one and returned one wrong answer. The latter filtered for 'Card' instead of 'card'. The 3B median was 2.28 seconds across all decisions. Full and hybrid jobs were interleaved, planner jobs ran separately, so timing is descriptive only.

## Method

The rule-based planner extracts operations, dates, status filters and ranking limits. It checks retrieval coverage against table mentions, business terms and graph paths, falls back to full schema and ranks up to two schema-compatible examples from the existing three. SQL shape checks are conservative and can hold equivalent formulations. They cannot prove meaning. The original execution safeguards and one repair attempt remain active. Use human review.

Reference SQL runs through the restricted reader and is removed before generation. Reports share a hash of the questions, expected actions and reference results. The experiment uses llama.cpp Q4_K_M, four workers, seed 42 and temperature zero. The first control run predates route logging.

With the native stack and matching local model variables from the README, run these from the repository root.

    backend/.venv/Scripts/python backend/paired.py --fresh
    backend/.venv/Scripts/python backend/paired.py --fresh --planned

Repeat with the other model. These commands replace the corresponding current reports. Original planner runs are archived under first-fresh-planned-*.json.

Optional hosted comparison requires OPENAI_API_KEY. Add --hosted to each command to send synthetic questions and schema context to GPT-5.4 mini. This incurs API usage and uses the verbose proposal format. No hosted benchmark ran in this session.
