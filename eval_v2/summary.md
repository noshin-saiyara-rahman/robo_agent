# Evaluation summary

| Model | Answered | Correct | Accuracy | Avg steps | Questions with a recovered error | Avg time (s) | Server errors (not scored) |
|---|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite | 18 | 18 | 100% | 1.7 | 5 | 6.8 | 0 |
| gemini-3.1-flash-lite | 18 | 18 | 100% | 1.3 | 1 | 46.8 | 0 |

## Per question

| Question | gemini-3.5-flash-lite | gemini-3.1-flash-lite |
|---|---|---|
| How many rows and how many columns does the dataset have? | ✅ (1 steps) | ✅ (1 steps) |
| How many different models are in the data, and what are their names? | ✅ (1 steps) | ✅ (1 steps) |
| What is the average n_words per model? | ✅ (3 steps) | ✅ (1 steps) |
| Which one model has the highest average n_words? Reply with just that  | ✅ (1 steps) | ✅ (1 steps) |
| How many rows are there per domain? | ✅ (1 steps) | ✅ (1 steps) |
| What are the top 3 domains by number of rows, with their counts? | ✅ (1 steps) | ✅ (1 steps) |
| What is the median n_words overall? | ✅ (1 steps) | ✅ (1 steps) |
| What percent of rows have n_words greater than target_words? | ✅ (1 steps) | ✅ (1 steps) |
| For each model, what share of rows have n_words within 10% of target_w | ✅ (3 steps) | ✅ (1 steps) |
| Which one model overshoots target_words the most on average, and by ho | ✅ (3 steps) | ✅ (1 steps) |
| Which one model has the most rows where n_words is more than 20% below | ✅ (6 steps) | ✅ (6 steps) |
| Which one model has the most rows where n_words is more than 5% below  | ✅ (1 steps) | ✅ (1 steps) |
| What is the correlation between n_words and target_words? | ✅ (1 steps) | ✅ (1 steps) |
| Within the 'physics' domain, which task_type has the highest average n | ✅ (1 steps) | ✅ (1 steps) |
| Among domains with at least 100 rows, which has the highest average n_ | ✅ (3 steps) | ✅ (1 steps) |
| Now do the same for target_words. | ✅ (1 steps) | ✅ (1 steps) |
| What is the average price? | ✅ (1 steps) | ✅ (1 steps) |
| Which column has the most missing values? | ✅ (1 steps) | ✅ (1 steps) |

## Failures to review by hand

None.