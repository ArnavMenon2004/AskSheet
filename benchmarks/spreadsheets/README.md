# Spreadsheet test

- `locked_questions.txt`: 150 questions on 24 files. Only for final scores. Don't tune anything on its individual mistakes.
- `tuning_questions.txt`: 50 questions on 10 other files, for trying things out.
- `final_questions.txt`: 150 new questions on 24 files no model has been trained or tested on. Written and locked on 30 December 2026, before the 4B was trained. **Run once per finished model.** `frozen_final.sha256` holds its fingerprints and `final_files.json` its sources.
- `REVIEW.md`: the locked questions with their expected answers, for a person to check.
- `files.json` and `fetch.py`: which files are used, from fixed versions, and how to download them.
- `frozen.sha256`: fingerprints of the cleaning code and questions. Updated on 29 December 2026 for the heading and empty-file checks, after confirming that all 34 files here open exactly as before.

Run from the project folder (in PowerShell, set `$env:T2S_GROUP` first instead):

```
cd web && T2S_GROUP=locked npx vitest run && cd ..
python benchmarks/score_spreadsheets.py check
python benchmarks/score_spreadsheets.py <llama-server> 8097 locked label=model.gguf
python benchmarks/score_spreadsheets.py report <label>      # totals and spread across files, from saved answers
python benchmarks/check_tidying.py
```

## Sources

- [FiveThirtyEight data](https://github.com/fivethirtyeight/data), CC BY 4.0
- [TidyTuesday](https://github.com/rfordatascience/tidytuesday), CC0 1.0. The data it collects comes from other sources that may have their own terms.
