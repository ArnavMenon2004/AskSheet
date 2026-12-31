# Training results

`correct` means the query returned the same rows as the reference query. Spider: 839 questions on 20 databases the model was not trained on. Margin of error is about ±3.4 points.

## Run 1 (24 December 2026)

LoRA on 24,856 Gretel examples, 2 epochs, learning rate 2e-4. 45 minutes on a Kaggle T4.

| Model | Spider | One table | Several tables or steps | Gretel held-out (500) |
|---|---|---|---|---|
| Untrained 0.5B | **50.7%** | 68.8% | 25.2% | 47.8% |
| Fine-tuned 0.5B | **43.3%** | 53.3% | 29.2% | 71.0% |
| Untrained 1.5B | 63.5% | 80.8% | 39.3% | 55.4% |

**Fine-tuning made Spider worse:** 82 questions became right and 144 became wrong. The logged failures all joined tables the question didn't need.

**Cause:** only 2% of a sample of training examples showed a table the answer didn't use, against 93% of Spider questions. The model learned to use every table it was shown.

## Run 2 (27 December 2026)

Changes: unrelated tables from the same subject added to most training examples (85% now show an unneeded table, up from 3%), 1 epoch, and four versions compared on 640 practice questions from 40 other databases. 67 minutes on a Kaggle T4. The saved notebook is [runs/run2_full.ipynb](runs/run2_full.ipynb).

| Practice questions | Correct |
|---|---|
| Untrained 0.5B | 56.6% |
| Gentle (5e-5), half strength | 61.9% |
| Gentle (5e-5), full strength | 62.0% |
| **Normal (2e-4), half strength** | **63.3%** (chosen) |
| Normal (2e-4), full strength | 63.0% |
| Untrained 1.5B | 70.6% |

The four trained versions are too close together to say which is truly best.

| Test: 838 Spider questions | Correct | One table | Several tables or steps | Failed to run |
|---|---|---|---|---|
| Untrained 0.5B | 50.7% | 68.7% | 25.5% | 34.1% |
| **Fine-tuned 0.5B** | **57.6%** | 78.5% | 28.4% | 23.5% |
| Untrained 1.5B | 63.4% | 80.8% | 39.0% | 19.3% |

**Fine-tuning helped:** 92 questions became right and 34 became wrong (sign test, p < 0.000001). It closes just over half of the gap to the 1.5B model.

**Limits:**
- Questions needing several tables or steps barely improved (+2.9 points).
- Run 1 was scored on the same test databases, and its failures led to the change in run 2. The test wasn't used to choose between run 2's versions.
- A few questions have tied answers, so the same query can be marked right once and wrong another time.
- These scores are for the full-size model. See run 3 for the compressed browser file.

The model file from this run was lost when the session was switched off, so `RUN = "final"` rebuilds the chosen version.

## Run 3 (28 December 2026)

Rebuild of run 2's chosen version (`RUN = "final"`) to get the model file. 37 minutes on a Kaggle T4. Log: [runs/run3_final.log.txt](runs/run3_final.log.txt).

| Model | Practice (639) | Test (837) | One table | Several tables or steps | Failed to run |
|---|---|---|---|---|---|
| Untrained 0.5B | 56.3% | 50.7% | 68.6% | 25.5% | 34.2% |
| **Fine-tuned 0.5B** | **62.6%** | **57.2%** | 78.3% | 27.8% | 24.4% |

90 questions became right and 35 became wrong. This matches run 2 within the margin of error. The website will use this run's file.

### Compressed file for the website

Both models in the same 4-bit format (Q4_K_M), scored on the same 837 test questions with llama.cpp on a laptop. Script: [benchmarks/score_gguf.py](../benchmarks/score_gguf.py).

| Model | Test | One table | Several tables or steps | Failed to run |
|---|---|---|---|---|
| Untrained 0.5B | 50.3% | 68.4% | 24.9% | 36.7% |
| **Fine-tuned 0.5B** | **55.9%** | 76.6% | 26.9% | 24.6% |

87 questions became right and 40 became wrong (sign test, p < 0.0001). Compression cost 1.3 points, which is within the margin of error. Quote 57.2% for the full-size model and 55.9% for the one on the website.

## Before run 4: checks (28 December 2026)

**Training data.** In a hand check of 34 working Gretel examples, about 1 in 5 had SQL that didn't properly answer its question. Half of the checked examples had tables of 3 rows or fewer, and only 14% used a join.

**Wrong answers.** Of the 369 test questions the compressed model got wrong, 164 failed because it looked for a column in the wrong table, and 126 used different text values from the reference (such as `'Female'` for `'F'`). These counts overlap.

**Quick ideas, tried on 269 practice questions without training:**

| Model | As it is | With a second try | With sample values shown |
|---|---|---|---|
| Fine-tuned 0.5B | 62.1% | 62.1% | 63.2% |
| Untrained 1.5B | 69.1% | 70.6% | 70.6% |

None of these gains is bigger than the margin of error (±5.8 points).

**Leak avoided.** 916 questions in the Spider training file are about the 20 test databases. `t2s.spider_training_items` removes them, and the notebook stops if any test or practice question reaches the training data.

**Run 4 changes:** 4,584 human-written Spider questions on 106 databases (each used twice), fewer Gretel examples, sample values in the prompt, and a 1.5B model as well. The test mistakes above helped choose these changes, so the test isn't fully untouched. The website must also show sample values before it uses a model from run 4.

## Run 4 (28 December 2026)

Changes are listed above. 157 minutes on a Kaggle T4. Log: [runs/run4_full.log.txt](runs/run4_full.log.txt). Full strength won for both models. All models here saw sample values.

| Test: 837 Spider questions | Correct | One table | Several tables or steps | Failed to run |
|---|---|---|---|---|
| Untrained 0.5B | 52.0% | 71.3% | 24.9% | 33.6% |
| **Fine-tuned 0.5B** | **61.1%** | 78.5% | 36.7% | 22.6% |
| Untrained 1.5B | 65.5% | 82.4% | 41.8% | 20.0% |
| **Fine-tuned 1.5B** | **73.4%** | 85.0% | 57.0% | 10.3% |

A second try at failed queries added 0.2 points or less to the fine-tuned models.

**Compressed files (Q4_K_M), same test on a laptop:**

| Model | Correct | One table | Several tables or steps | Failed to run |
|---|---|---|---|---|
| Fine-tuned 0.5B | 58.9% | 75.8% | 35.2% | 24.1% |
| Fine-tuned 1.5B | 69.4% | 81.4% | 52.7% | 14.5% |

- Against run 3's compressed 0.5B (55.9%): 103 newly right, 78 newly wrong. That could still be luck (p = 0.07).
- Compression cost the 1.5B 4 points. Lighter compression might keep more of it, in a bigger file.

**In the website:** of 16 questions about the sample shop, each model got about 11 right, so the 1.5B's lead didn't show there. A larger test with spreadsheet-style questions is needed.

## Spreadsheet test (28 December 2026)

150 locked questions on 24 real spreadsheets, plus 50 tuning questions on 10 others. Files are opened by the website's own code, and models are the compressed ones visitors get. "Tidied" means the site's new cleaning is on. See [benchmarks/spreadsheets](../benchmarks/spreadsheets/README.md).

| Locked test, 150 questions | Not tidied | Tidied | Familiar query shapes (103) | Unfamiliar (47) |
|---|---|---|---|---|
| Untrained 0.5B | 68 (45.3%) | 75 (50.0%) | 57 | 18 |
| **Fine-tuned 0.5B** | 79 (52.7%) | **85 (56.7%)** | 61 | 24 |
| Untrained 1.5B | 91 (60.7%) | 100 (66.7%) | 75 | 25 |
| **Fine-tuned 1.5B** | 88 (58.7%) | **102 (68.0%)** | 74 | 28 |

The last two columns are for tidied files. "Familiar" means the reference SQL has the same shape as a human-written training example.

- **Training did not clearly help here.** 1.5B: 12 newly right, 10 newly wrong (p = 0.83). 0.5B: 22 against 12 (p = 0.12). The large Spider gains did not carry over to ordinary spreadsheet questions.
- **Tidying** helped the 1.5B (18 against 4, p = 0.004). For the 0.5B it could be luck (10 against 4, p = 0.18).
- **The 1.5B beats the 0.5B** (26 against 9, p = 0.006).
- Tuning set, not tidied to tidied: 0.5B 20 to 36 of 50, 1.5B 26 to 43 of 50. This overstates the benefit, because messy files were chosen and import bugs were fixed using them.
- Tidying check: 177,875 values compared with the raw files. The only 7 differences are accented letters, caused by Node's text decoder; a browser reads them correctly.

**How locked it is.** The cleaning code was frozen before the locked files were opened, with one exception: a first look showed `6/17/47` read as 2047, so that file was moved to the tuning set and the bug fixed. The questions were written by Claude after looking at the files, and checked before any model saw them. This baseline is the first use of the locked set. Only totals were looked at, not individual mistakes.

**Grading.** `t2s.grade` now checks row order when a sorted list is asked for, accepts any choice among ties, and accepts months written differently. Regrading Spider with it: untrained 0.5B 50.2 to 49.9%, run 4 0.5B 58.7 to 58.0%, run 4 1.5B 69.5 to 69.1%. The tables above still use the old rules.

## Run 5 (29 December 2026)

**Why:** run 4 improved on Spider but was level with the untrained 1.5B on real spreadsheets (102 against 100 of 150).

**What's different**
- 8,964 new examples about 147 real spreadsheets, prepared by the website's own code (`spreadsheets/README.md`).
- Spider examples are used once instead of twice, and fewer Gretel ones are used, because about 1 in 5 of those I read had a poor answer.
- The strength is chosen by the average of two practice scores: 200 questions on 31 spreadsheets and the Spider practice databases.
- The locked spreadsheet questions are not in the notebook. The finished browser models are scored on them once, on the laptop.

**Worth using if** the 1.5B clearly beats the untrained one on the locked spreadsheet test. If not, the site uses the untrained 1.5B.

**Full-size scores (Kaggle, `runs/run5_full.log.txt`), untrained -> trained**
- 1.5B: practice spreadsheets 68.5% -> 84.5% (200 questions), Spider test 65.6% -> 72.7% (838).
- 0.5B: practice spreadsheets 50.5% -> 74.5%, Spider test 51.9% -> 59.1%.

**Compressed 1.5B on the locked spreadsheet test (files tidied, run once, 29 December): 112 of 150 (74.7%)**, against 100 (66.7%) untrained and 102 (68.0%) for run 4.
Against the untrained model it fixed 19 and broke 7 (two-sided sign test p = 0.029). Against run 4: fixed 19, broke 9 (p = 0.087, could be luck).
Without tidying: 100 of 150, against 91 untrained. The practice gain is larger, probably because the practice questions and training examples share an author and the practice score picked the strength.

**Compressed 0.5B on the locked spreadsheet test (files tidied, run once, 29 December): 102 of 150 (68.0%)**, against 75 (50.0%) untrained and 85 (56.7%) for run 4.
Against the untrained model it fixed 37 and broke 10 (p = 0.0001). Against run 4: fixed 27, broke 10 (p = 0.008). It is level with the untrained 1.5B (100), at 398 MB instead of about 1.1 GB.
The trained 1.5B is 10 ahead of it (fixed 19, broke 9, p = 0.087, could be luck).
Without tidying: 95 of 150. Practice (the 150 newer questions, compressed): 0.5B 69 -> 108, 1.5B 96 -> 117.

The first 0.5B download was damaged (142.6 of 397.8 MB blank). A second download was complete and matched it everywhere else, so the Kaggle file was fine. SHA-256 of the good files:
- 0.5B `2197dce350367edaa4b88b25b0c442f2a7919f603d8047934423362fe1001c64`
- 1.5B `b403e6b11e20d3d355661e6f23257254d04cec04ef3d2eb151e128446832fd42`

**Decision:** both pass, so both replace the run 4 models.

## Grading change and per-file scores (29 December 2026)

**Rule change:** a plain list with repeated rows now counts as right if removing the repeats gives the reference list. Counts and totals are unaffected. All saved answers were graded again with the same rule. Only totals were looked at for the locked test. **These replace the spreadsheet totals above.**

| Browser version, tidied files | Locked (150) | Average / middle / lowest file (24) |
|---|---|---|
| Untrained 0.5B | 77 (51.3%) | 52 / 50 / 17% |
| Run 4 0.5B | 86 (57.3%) | 57 / 57 / 0% |
| **Run 5 0.5B** | **103 (68.7%)** | 68 / 67 / 33% |
| Untrained 1.5B | 103 (68.7%) | 69 / 67 / 33% |
| Run 4 1.5B | 104 (69.3%) | 69 / 67 / 17% |
| **Run 5 1.5B** | **114 (76.0%)** | 76 / 69 / 33% |

- Run 5 against untrained: 0.5B fixed 37, broke 11 (p = 0.0002). 1.5B fixed 19, broke 8 (**p = 0.052, now borderline**; it was 0.029 under the old rule, because the untrained model gained 3 and the trained one 2).
- Practice (200 questions, 31 files): run 5 0.5B 155 (77.5%), 1.5B 167 (83.5%).
- With 5 to 8 questions per file, one file's score is very rough.

**Questions a file can't answer** (35 on the practice files, `score_spreadsheets.py ... missing`): both run 5 models said so 0 of 35 times, because they were never taught to. The 0.5B returned a made-up answer 25 times and the 1.5B 29 times; the other queries failed to run. 400 training examples for this are in the notebook for the next run, with a switch to turn them off.

## Run 6 plan (written 29 December 2026, before the run)

**Changes since run 5**
1. 3,124 targeted spreadsheet examples (things that repeat, percentages inside a group, lists in a cell, dates and years, zero against blank, look-alike columns). The kinds came from reading the practice mistakes, never the locked ones.
2. 400 examples of questions a file can't answer.
3. Qwen3-4B rewords up to 1,600 targeted questions. A new wording is used only if all names and numbers survive and that model writes the same query for both wordings.
4. Reward training (GRPO), up to 45 minutes per model. Kept only if the average of the two practice scores rises.

**How it will be judged:** practice first. Then the locked test, once per final model, against run 5's 103 (0.5B) and 114 (1.5B) of 150.
The practice mistakes shaped the new examples, so practice gains will look better than real ones. The locked test has now been used for three rounds, so a new set of questions would make a fairer final claim.
**Run 5 stays the released version** for either size that doesn't improve.

## Run 6 results (29 December 2026)

Full run on Kaggle: 268 minutes, `runs/run6_full.log.txt`. 628 of 1,600 rewordings passed the checks and were used.

| Browser version, tidied files | Untrained | Run 5 | Run 6 | Run 6 against run 5 |
|---|---|---|---|---|
| **0.5B, locked (150)** | 77 (51.3%) | 103 (68.7%) | **102 (68.0%)** | fixed 13, broke 14 (p = 1.0) |
| **1.5B, locked (150)** | 103 (68.7%) | 114 (76.0%) | **119 (79.3%)** | fixed 12, broke 7 (p = 0.36, could be luck) |
| 0.5B, practice (200) | - | 155 (77.5%) | 159 (79.5%) | fixed 22, broke 18 (p = 0.64) |
| 1.5B, practice (200) | - | 167 (83.5%) | 171 (85.5%) | fixed 14, broke 10 (p = 0.54) |
| 0.5B, says "not in this file" (35) | - | 0 | 21 (60%) | |
| 1.5B, says "not in this file" (35) | - | 0 | 30 (86%) | |

- Against untrained on the locked test: 0.5B fixed 34, broke 9 (p = 0.0002). 1.5B fixed 24, broke 8 (p = 0.007; run 5's 0.052 was borderline).
- Wrongly said "not in this file" on answerable questions: 0.5B 4 of 150 locked and 4 of 200 practice, 1.5B 0 of 150 and 4 of 200.
- Full-size Spider test, untrained -> run 6: 0.5B 51.7% -> 61.3%, 1.5B 65.5% -> 73.0%.
- Reward training: not kept for the 0.5B (practice average 76.5 -> 75.1). Kept for the 1.5B on a tiny gain (84.8 -> 85.1): databases 80.2 -> 82.7, spreadsheets 89.5 -> 87.5.
- The locked test has now been run for three rounds of trained models (4, 5 and 6), so small differences on it mean little.

**Reading:** this round's gain in ordinary accuracy is within luck for both sizes. The clear gain is saying when a file can't answer. By the rule written before the run, the 0.5B did not improve on the locked test.

SHA-256: 0.5B `dd89135402f11a4535b768e1cd1f85f6ae075bd762b9dc76c531d5242df82c27`, 1.5B `4ebc1349baad11ba7490c1b6dcbce55dcb85aa9b6eb930fccd4a14d5dddb6557`

## Aiming for 85% (29 December 2026)

Goal set by the owner: at least 85%. On the locked test that is 128 of 150; run 6's 1.5B has 119.

**Tried without training, on the 200 practice questions only (run 6 1.5B, 171 right)**

| Idea | Right | Verdict |
|---|---|---|
| Retry a query that fails | 171 | No gain; only 2 fail to run |
| Vote between 6 answers | 173 | Small gain for about 6 times the work |
| Best of 6 if the right one were always chosen | 181 | The ceiling for voting |
| Look up the question's words and add them to the sample values | 172 (0.5B: 159 -> 157) | No real gain |
| Same, as a note after the question | 163 (0.5B: 159 -> 153) | Worse |

Compression costs about 4 of 200 (87.5% full size, 85.5% compressed).

**Next:** `compare_models.ipynb` (from `build_comparison.py`) gives five free models the same 2,400 examples and the same 200 practice questions, to pick a stronger starting point.
Qwen2.5-Coder-3B is left out because its licence is for research only.

**Rule for the final claim:** the locked test has been used for three rounds, so repeating it until it passes would prove nothing. The 85% has to be reached on a **new** test of 150 questions on files not used so far, written before the final model exists and run once.

### Comparison of five starting models (30 December 2026, Kaggle, 107 minutes)

Same 2,400 examples and same 200 practice spreadsheet questions, full-size models. The margin on each score is about 5 points either way.

| Model | Untrained | After short training | Short training time | Compressed size |
|---|---|---|---|---|
| Qwen3.5-4B | 163 (81.5%) | **175 (87.5%)** | 35 min (hit the limit at 143 of 150 steps) | 2.74 GB |
| Qwen3.5-2B | 131 (65.5%) | 168 (84.0%) | 19 min | 1.28 GB |
| Qwen3-1.7B | 132 (66.0%) | 167 (83.5%) | 8 min | 1.11 GB |
| Granite 4.2 3B | 146 (73.0%) | 165 (82.5%) | 16 min | 2.1 GB |
| Qwen2.5-Coder-1.5B (used now) | 141 (70.5%) | 164 (82.0%) | 8 min | 0.99 GB |

- The four smaller models are within 4 questions of each other, so this does not separate them.
- The 4B leads by 11 questions over the 1.5B. That could still partly be luck, but it was also well ahead before training.
- Practice scores run high: run 6's compressed 1.5B got 85.5% on practice and 79.3% on the locked test.
- The website's engine (wllama 4.1.0) includes the `qwen35` model type. Loading and speed in a browser are not tested yet.
- A model whose true accuracy is exactly 85% would reach 128 of 150 only about half the time; at 87% it is about 77%.
- Estimated full training for the 4B at the speed seen here: about 6 hours for 22,234 examples, without reward training.

Log: `runs/compare_models.log.txt`

**Browser speed check (30 December 2026).** The untrained Qwen3.5-4B (Unsloth's Q4_K_M, checksum matched) loads and answers in wllama 4.1.0 on the owner's laptop: processor only, 6 threads, running on battery. Eight practice questions, two on each of four files.

| | Run 6 1.5B | Qwen3.5-4B |
|---|---|---|
| Load from disk | 3.5 s | 12.8 s |
| First question on a file | 3.6 to 9.2 s | 11.5 to 27.5 s |
| Second question on the same file | 1.0 to 1.7 s | 4.5 to 6.5 s |

Most of the first wait is reading the column list, at about 11 tokens a second for the 4B. The engine keeps it for the next question, so the website could read it as soon as a file opens. Not tested: phones, Safari, laptops with less than 16 GB of memory.

### Round 7: Qwen3.5-4B (prepared 30 December 2026)

- **New test, locked before training:** `final_questions.txt`, 150 questions on 24 files no model has been trained or tested on. The finished 4B and the current 1.5B each get one run on it. The goal is 128 of 150 (85%).
- **Notebook:** `train_4b.ipynb`, built by `build_4b.py` from the same data and scoring as run 6. Changes: Qwen3.5-4B, "thinking" switched off in training as on the website, no reward training, a time limit and a time estimate, and temporary files kept out of Kaggle's 20 GB output folder.
- **Checked on the laptop with a tiny model of the same type:** the whole notebook runs; the saved file opens and receives the same prompt text as in training; only the SQL and its end mark are learned. The real 4B has not been through the full notebook yet.
- **Quick check on Kaggle (480 examples, 26 minutes, no errors, 2,741 MB browser file).** Small samples, so margins are about 9 to 16 points:

| Version | Spreadsheets (50) | Practice databases (41) | Not in the file (35) |
|---|---|---|---|
| Untrained | 88.0% | 85.4% | 0% |
| Half strength | 88.0% | 78.0% | 42.9% |
| Full strength | 76.0% | 73.2% | not scored |

- **What changed because of it:** full training would have taken about 8.6 hours plus 1.5 for the rest, and full strength scored below the untrained model. The full run now uses 9,000 examples (6,500 spreadsheet, 2,000 human-written, 500 computer-made) instead of about 22,000, half the learning rate (1e-4), and also considers a copy saved halfway through training. Estimated training time: 3.5 hours.

#### Round 7 result (30 December 2026)

Full run: 8,972 examples, 561 steps, 234 minutes on Kaggle, no errors. Half strength was chosen. File: `text-to-sql-4b-q4_k_m.gguf`, 2,741 MB, sha256 `fd127db9c2668374bcd2b34a467663246689fdb1e7c6b5f186608d0327019ecb`.

| New locked test (150 questions, 24 files), compressed files, one run each | Right |
|---|---|
| **Trained 4B** | **132 (88.0%)** |
| Untrained 4B (Unsloth's compressed file) | 124 (82.7%) |
| Run 6 1.5B | 117 (78.0%) |

- **The 85% goal (128 of 150) is met.** The 95% range for the 4B is about 82% to 92%.
- **Against the 1.5B:** 20 questions only the 4B got right, 5 only the 1.5B (p = 0.004), so the gain is real.
- **Against the untrained 4B:** 12 against 4 (p = 0.08), so this gain could still be luck on this test alone. Practice agrees with it: 81.5% to 90.0% on 200 spreadsheet questions, 85.3% to 88.6% on 639 database questions (full precision).
- **Can't-answer questions (35, practice files):** 0% before training, 71.4% after. None of the 150 locked questions was wrongly refused.
- **Spider test (838):** 79.7%, or 82.2% with a second try. The untrained 4B was not scored on it.
- **In the browser on the laptop:** loads in 6 seconds once downloaded; first question on a file 7 to 29 seconds, the next 4 to 6 seconds.
- `final_questions.txt` has now been used. Don't choose between future models with it.

**Speed options for the trained 4B (30 December 2026, in the browser on the owner's laptop, one 240-token file, one run each).** First question / next question: 6 threads 15.4 s / 3.5 s; 10 threads 16.3 / 5.0; 8 threads 20.4 / 5.0; 4 threads 25.7 / 5.9; integrated graphics 16.2 / 6.9; 6 threads with the file read beforehand (18.9 s in the background) **4.7** / 5.1. The laptop slows down as it warms up (6 threads ran first), so small gaps between thread counts mean little. Reading the file early is the clear win. Not tested: a separate graphics card.

**Speed-up techniques checked for the trained 4B (30-31 December 2026).** Browser timings on the owner's laptop; accuracy on the 200 practice questions, compressed file (178 right, 89.0%).

| Technique | Result |
|---|---|
| Reading the file early (prefix caching) | First answer about 5 s instead of 15-28 s. Use it. |
| Q4_0 compression | About 6% faster when alternated with Q4_K_M. Not worth it. |
| Q3_K_M compression | Slower than Q4_K_M. |
| 8-bit KV cache | No real change (5.3 / 5.7 s against 5.5 / 6.0 s). |
| Guessing ahead without a draft model (`ngram-simple`) | 0 of 40 guessed tokens accepted; writing got slower. |
| Leaving out sample values (35% of the prompt on average) | 167 right instead of 178. Rejected. |
| Both small models answer, the 4B decides when they disagree | 177 right; the 4B is needed for 47 of 200. Needs 4.1 GB of downloads and three models in memory. Later, if at all. |
| Integrated graphics (WebGPU) | No faster to a first answer, slower to write. A separate graphics card is untested. |

To check when switching models on the website: the timing page stalled after loading several large models in a row.

**Website checks before adding the 4B (31 December 2026).** Tested in the browser with the three trained models served locally.

- **Time limits:** a result query stops after 20 seconds and the database keeps working. An answer stops after 5 minutes with a suggestion to use Fast.
- **Stop button:** it took up to 52 seconds to work with the 4B, because the engine only checks between steps of 512 tokens. Steps are now 128 (same speed; 32 was about 25% slower), and the page responds at once.
- **Exact versions:** model links name one commit instead of `main`; a test checks this.
- **Thinking off:** sent with every request.
- **Switching models:** six changes in a row worked. The earlier stall was in the timing page.
- **102-column file, about 1,100 tokens, first / next question:** 0.5B 11 s / 0.7 s; 1.5B 36 s / 1.8 s; 4B about 105 s / 5 s. All three gave the same, correct SQL.
- `db.ts` changed (only how a result query is run). All 58 prepared test files came out identical, so the earlier scores still apply; its fingerprint in `frozen.sha256` was updated.

**All three models on the website (31 December 2026).** The website and `upload/` now use run 6's 0.5B and 1.5B and run 7's 4B.

- **0.5B on the final questions, run once so all three share a test:** 110 of 150 (73.3%), against 117 for the 1.5B and 132 for the 4B.
- **Early reading:** the site reads a file as soon as it opens. The 4B's SQL then started 1.3 s after asking (3.0 s for the full answer), 16 s after a small file was opened. Asked straight away: 8.1 s and 9.4 s.
- **Live SQL**, a warning above 50 columns, and no 4B choice on phones.
- **Bug fixed:** a file dropped while the sample data was still opening was lost.
