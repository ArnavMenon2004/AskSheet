---
license: apache-2.0
language: en
base_model:
- Qwen/Qwen2.5-Coder-0.5B-Instruct
- Qwen/Qwen2.5-Coder-1.5B-Instruct
- Qwen/Qwen3.5-4B
datasets:
- xlangai/spider
- gretelai/synthetic_text_to_sql
tags:
- text-to-sql
- duckdb
- gguf
---

# Text-to-SQL for DuckDB, small enough for a browser

Three fine-tuned models that turn an English question about a spreadsheet into a DuckDB query. All of them run inside a web browser, so the data never leaves the device.

| File | Size | Based on | Right on 150 new questions |
|---|---|---|---|
| `text-to-sql-0.5b-q4_k_m.gguf` | 398 MB | Qwen2.5-Coder-0.5B-Instruct | 110 (73%) |
| `text-to-sql-1.5b-q4_k_m.gguf` | 986 MB | Qwen2.5-Coder-1.5B-Instruct | 117 (78%) |
| `text-to-sql-4b-q4_k_m.gguf` | 2.7 GB | Qwen3.5-4B | **132 (88%)** |

**How they were tested:** 150 questions about 24 real spreadsheets that were never used for training, scored once per model with the exact files above. A query is right if it returns the same answer as the reference query. The margin of error is about 5 to 7 points. The questions were written for this project with an AI assistant.

**What training added:** on the same questions the untrained 4B got 124 (83%), so its gain of 8 could partly be luck (p = 0.08). On an earlier set of 150 questions, training took the 0.5B from 77 to 102 right and the 1.5B from 103 to 119.

## Training

Supervised fine-tuning with LoRA, then merged and compressed to Q4_K_M.

| Examples used | 0.5B and 1.5B | 4B |
|---|---|---|
| Real spreadsheets (questions made for this project) | 12,482 | 6,500 |
| Spider (written by people) | 4,582 | 2,000 |
| Gretel (synthetic) | 5,234 | 500 |

Very long examples were left out (64 and 28). Every training query was run in DuckDB first. The 1.5B also had a short round of reward training, where it was scored on whether its queries gave the right answer.

## Prompt

System message (the comments hold up to three common values from each text column):

```
You write DuckDB SQL. Reply with one SQL query and nothing else.

CREATE TABLE customers(id BIGINT, city VARCHAR /* Mumbai, Delhi, Pune */);
```

User message: the question.

For the 4B, switch thinking off (`enable_thinking: false` in the chat template). All scores use temperature 0.

## Limits

- Between 1 and 3 answers in 10 are wrong, depending on the model. Check the SQL before relying on it.
- Questions that need several tables are harder than questions about one.
- The models were taught to say when a file doesn't hold the answer, but they don't always. On 35 such questions they said so 21 (0.5B), 30 (1.5B) and 25 (4B) times.

## Credits

[Qwen2.5-Coder and Qwen3.5](https://huggingface.co/Qwen) (Apache 2.0), [Spider](https://huggingface.co/datasets/xlangai/spider) (CC BY-SA 4.0), [Gretel synthetic text-to-SQL](https://huggingface.co/datasets/gretelai/synthetic_text_to_sql) (Apache 2.0), [FiveThirtyEight data](https://github.com/fivethirtyeight/data) (CC BY 4.0) and [TidyTuesday](https://github.com/rfordatascience/tidytuesday) (CC0).
