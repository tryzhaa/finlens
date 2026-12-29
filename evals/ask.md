# Questions (dev)

Run 2026-12-29 with qwen2:7b and nomic-embed-text. Synthetic documents and prompts tuned on dev, so optimistic. Intervals are 95% and wide: few questions per type.

| Type | Questions | Answer correct | Citations correct |
|---|---|---|---|
| lookup | 10 | 100% (100%-100%) | 100% (100%-100%) |
| sum | 5 | 100% (100%-100%) | 100% (100%-100%) |
| count | 4 | 100% (100%-100%) | 100% (100%-100%) |
| max | 3 | 100% (100%-100%) | 67% (0%-100%) |
| risk | 4 | 100% (100%-100%) | 100% (100%-100%) |
| not_found | 4 | 100% (100%-100%) | 100% (100%-100%) |
| line_item | 10 | 70% (40%-100%) | 60% (30%-90%) |
| all | 40 | 92% (85%-100%) | 88% (78%-98%) |

## Search on line-item questions

recall@5 is the share of the right pages in the top five, so it cannot reach 100% when there are more than five.

| Method | Filters | Wording | recall@5 | MRR@10 |
|---|---|---|---|---|
| keyword | all filters | all | 79% | 0.90 |
| keyword | all filters | printed | 68% | 0.90 |
| vector | all filters | all | 77% | 1.00 |
| vector | all filters | printed | 68% | 1.00 |
| hybrid | all filters | all | 79% | 1.00 |
| hybrid | all filters | printed | 68% | 1.00 |
| keyword | month off | all | 20% | 0.44 |
| keyword | month off | printed | 29% | 0.57 |
| vector | month off | all | 26% | 0.45 |
| vector | month off | printed | 25% | 0.41 |
| hybrid | month off | all | 20% | 0.44 |
| hybrid | month off | printed | 23% | 0.66 |
| keyword | all filters | paraphrase | 90% | 0.90 |
| vector | all filters | paraphrase | 86% | 1.00 |
| hybrid | all filters | paraphrase | 90% | 1.00 |
| keyword | month off | paraphrase | 11% | 0.32 |
| vector | month off | paraphrase | 26% | 0.50 |
| hybrid | month off | paraphrase | 16% | 0.22 |
