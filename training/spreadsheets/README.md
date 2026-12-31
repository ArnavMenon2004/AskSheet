# Spreadsheet training examples and practice questions

| File | What it is |
|---|---|
| `train/`, `practice/` | Public CSV files. `files.json` says where each came from |
| `prepared/` | The same files after the website's own import and cleaning (`web/src/lib/prepare.bench.ts`) |
| `describe.txt` | Written by hand: what a row is and what each useful column means, for 147 files |
| `dropped.json` | Files left out because they resemble a practice or test file |
| `make_examples.py` | Turns `describe.txt` into questions and SQL: `python make_examples.py 64` |
| `examples.json` | The result: 8,958 examples |
| `make_targeted.py`, `targeted_examples.json` | 3,124 more, aimed at the mistakes run 5 made on the practice questions: `python make_targeted.py 45` |
| `make_rewards.py`, `reward_examples.json` | 1,257 questions with up to 40 real rows from 55 files, for reward training |
| `check_examples.py` | Checks that every query fits the table shown with it |
| `practice_questions.txt` | 150 hand-written questions on 21 other files. With the 50 tuning questions, these choose between versions |
| `make_missing.py`, `missing_examples.json` | 400 training examples a file can't answer: 200 with the needed column taken out, 200 about something never there |
| `missing_questions.txt` | 35 hand-written questions the practice files can't answer, to check the model says so |

The SQL comes from patterns, so it is right as long as the description of the column is right.
Questions are dropped if the answer is empty, blank or a tie, or if a practice, tuning or locked question has the same wording.

Checked by hand: about 170 random examples from earlier builds. Every query did what its question said. Around 1 in 50 questions made little sense
(such as average losses by month of birth); the kinds that caused this were removed. The wording is plainer and more repetitive than real people's.

Sources: [FiveThirtyEight](https://github.com/fivethirtyeight/data) (CC BY 4.0) and [TidyTuesday](https://github.com/rfordatascience/tidytuesday) (CC0;
the underlying data may have its own terms).

To rebuild, run in this order: `make_examples.py 64`, `make_targeted.py 45`, `make_missing.py 400`, `make_rewards.py 55`, `check_examples.py`, then `../build_notebook.py`.
