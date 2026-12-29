# Questions (test)

Run 2026-12-29 with qwen2:7b and nomic-embed-text. Synthetic documents and prompts tuned on dev, so optimistic. Intervals are 95% and wide: few questions per type.

| Type | Questions | Answer correct | Citations correct |
|---|---|---|---|
| lookup | 10 | 100% (100%-100%) | 100% (100%-100%) |
| sum | 5 | 100% (100%-100%) | 100% (100%-100%) |
| count | 4 | 100% (100%-100%) | 100% (100%-100%) |
| max | 3 | 100% (100%-100%) | 100% (100%-100%) |
| risk | 4 | 0% (0%-0%) | 0% (0%-0%) |
| not_found | 4 | 100% (100%-100%) | 100% (100%-100%) |
| line_item | 10 | 50% (20%-80%) | 30% (0%-60%) |
| all | 40 | 78% (65%-90%) | 72% (60%-88%) |

## Search on line-item questions

recall@5 is the share of the right pages in the top five, so it cannot reach 100% when there are more than five.

| Method | Filters | Wording | recall@5 | MRR@10 |
|---|---|---|---|---|
| keyword | all filters | all | 71% | 0.72 |
| keyword | all filters | printed | 70% | 0.84 |
| vector | all filters | all | 81% | 1.00 |
| vector | all filters | printed | 77% | 1.00 |
| hybrid | all filters | all | 77% | 0.78 |
| hybrid | all filters | printed | 75% | 0.87 |
| keyword | month off | all | 16% | 0.39 |
| keyword | month off | printed | 10% | 0.32 |
| vector | month off | all | 36% | 0.62 |
| vector | month off | printed | 41% | 0.62 |
| hybrid | month off | all | 29% | 0.45 |
| hybrid | month off | printed | 24% | 0.40 |
| keyword | all filters | paraphrase | 72% | 0.60 |
| vector | all filters | paraphrase | 85% | 1.00 |
| hybrid | all filters | paraphrase | 80% | 0.70 |
| keyword | month off | paraphrase | 23% | 0.47 |
| vector | month off | paraphrase | 31% | 0.63 |
| hybrid | month off | paraphrase | 34% | 0.51 |
