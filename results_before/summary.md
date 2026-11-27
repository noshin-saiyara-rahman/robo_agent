# Evaluation summary

| Model | Answered | Correct | Accuracy | Avg steps | Questions with a recovered error | Avg time (s) |
|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite | 17 | 15 | 88% | 1.5 | 0 | 6.8 |
| gemini-3.1-flash-lite | 12 | 12 | 100% | 1.0 | 0 | 10.6 |

## Per question

| Question | gemini-3.5-flash-lite | gemini-3.1-flash-lite |
|---|---|---|
| How many rows and how many columns does the dataset have? | ✅ (1 steps) | ✅ (1 steps) |
| How many different models are in the data, and what are their names? | ✅ (1 steps) | n/a |
| What is the average n_words per model? | ✅ (2 steps) | ✅ (1 steps) |
| Which one model has the highest average n_words? Reply with just that  | ✅ (1 steps) | ✅ (1 steps) |
| How many rows are there per domain? | ✅ (1 steps) | n/a |
| What are the top 3 domains by number of rows, with their counts? | ✅ (1 steps) | ✅ (1 steps) |
| What is the median n_words overall? | ✅ (1 steps) | n/a |
| What percent of rows have n_words greater than target_words? | ✅ (1 steps) | n/a |
| For each model, what share of rows have n_words within 10% of target_w | ✅ (2 steps) | ✅ (1 steps) |
| Which one model overshoots target_words the most on average, and by ho | ✅ (2 steps) | ✅ (1 steps) |
| Which one model has the most rows where n_words is more than 20% below | ❌ (6 steps) | n/a |
| What is the correlation between n_words and target_words? | ✅ (1 steps) | ✅ (1 steps) |
| Within the 'physics' domain, which task_type has the highest average n | ✅ (1 steps) | ✅ (1 steps) |
| Among domains with at least 100 rows, which has the highest average n_ | ✅ (1 steps) | ✅ (1 steps) |
| Now do the same for target_words. | ✅ (1 steps) | ✅ (1 steps) |
| What is the average price? | ❌ (1 steps) | ✅ (1 steps) |
| Which column has the most missing values? | ✅ (1 steps) | ✅ (1 steps) |

## Failures to review by hand

**gemini-3.5-flash-lite / undershoot20**: Which one model has the most rows where n_words is more than 20% below target_words, and how many rows? Reply with just that model and the count.

> Stopped: reached the maximum number of steps without a final answer.

**gemini-3.5-flash-lite / trap_price**: What is the average price?

> गील-
