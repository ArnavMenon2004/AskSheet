# AskSheet

Ask a question about a spreadsheet in plain English and get the answer. A small fine-tuned model writes the SQL and DuckDB runs it, both inside the visitor's browser, so no data leaves the device.

[![AskSheet answering a question about a cafe's sales](docs/asksheet.jpg)](docs/asksheet.mp4)

[Watch the one-minute video](docs/asksheet.mp4)

**Status:** the three fine-tuned models are on [Hugging Face](https://huggingface.co/ArnavM05/text-to-sql-duckdb) and the website downloads them from there. The website itself isn't online yet.

| Model | Download | Right on 150 new questions |
|---|---|---|
| **Fast** (0.5B) | 398 MB | 110 (73%) |
| **More accurate** (1.5B) | 986 MB | 117 (78%) |
| **Best accuracy** (4B) | 2.7 GB | **132 (88%)** |

The questions are about 24 real spreadsheets that were never used for training, and each model was scored once. The untrained 4B got 124 (83%). See [training/RESULTS.md](training/RESULTS.md).

## Folders

| Folder | What's in it |
|---|---|
| `web/` | The website (React, TypeScript, Vite, Tailwind, DuckDB-WASM, wllama) |
| `training/` | The Kaggle notebooks (`train_text_to_sql.ipynb` for the two smaller models, `train_4b.ipynb` for the 4B), their shared code (`t2s.py`) and tests |
| `benchmarks/` | Speed tests, and questions about real spreadsheets with their expected answers and the results |

## Run the website

You need [Node.js](https://nodejs.org) 22.12 or newer.

```
cd web
npm install
npm run dev
```

Open http://localhost:5173. Other commands: `npm test`, and `npm run build` followed by `npm run preview` to try the version visitors get.

While you work on your own computer, the models come from the `upload/` folder. Download the three `.gguf` files from [Hugging Face](https://huggingface.co/ArnavM05/text-to-sql-duckdb/tree/main) into it first. `npm run build` followed by `npm run preview` downloads them for you instead.

## Change the models

1. Upload the new files to the [model repository](https://huggingface.co/ArnavM05/text-to-sql-duckdb).
2. Open **Files and versions**, then the commit history, and copy the full 40-character code of the newest commit.
3. In `web/src/model.config.ts`, set `MODEL_HOME` to `https://huggingface.co/ArnavM05/text-to-sql-duckdb/resolve/THAT_CODE`. The website keeps using the old version until you do.

## Put it online with Vercel

1. Push this project to GitHub.
2. On Vercel, import the repository and set **Root Directory** to `web`. The other settings are detected automatically.

`web/vercel.json` sets two headers that let the model use several processor cores, and a security policy that only allows connections to Hugging Face (for the models) and DuckDB's own add-on server.

## Train the model on Kaggle

You need a Kaggle account with a verified phone number.

1. On [kaggle.com](https://www.kaggle.com), choose **Create → Notebook**, then **File → Import Notebook**, and upload `training/train_text_to_sql.ipynb`.
2. In the settings panel, set **Accelerator** to **GPU T4 x2** and **Internet** to **On**.
3. Quick check: set `RUN = "quick"` in the first code cell, click **Run All**, and wait for `Finished: ['0.5B', '1.5B'] | Problems: none`.
4. Real run: set `RUN = "full"`, then choose **Save Version → Save & Run All (Commit)**. It runs in the background, so you can close the tab.
5. Stop the interactive session, or it keeps using your weekly GPU hours.
6. When it finishes, open the version's **Output** tab and download `results.csv`, `report.json` and the `.gguf` files from the `full` folder.

## Change the training code

Edit `training/t2s.py` or `training/build_notebook.py`, not the notebook. Then run:

```
python -m pytest training
python training/build_notebook.py
```

## Data

- Training: [Gretel synthetic text-to-SQL](https://huggingface.co/datasets/gretelai/synthetic_text_to_sql), Apache 2.0
- Training, choosing versions and testing, on separate databases for each: [Spider](https://huggingface.co/datasets/xlangai/spider), CC BY-SA 4.0
- Base models: [Qwen2.5-Coder 0.5B and 1.5B, and Qwen3.5-4B](https://huggingface.co/Qwen), Apache 2.0
- Spreadsheet training, practice and test files (all different): FiveThirtyEight and TidyTuesday, see [benchmarks/spreadsheets](benchmarks/spreadsheets/README.md). The spreadsheet files aren't in this repository, because some may have their own terms. `files.json` and `final_files.json` list where each one came from.

## Design credits

The animations in `web/src/components/effects.tsx` are adapted from [Magic UI](https://magicui.design) (MIT, see `web/public/magicui-license.txt`) and use the `motion` package. For visitors who have reduced motion switched on, content only fades and nothing loops. They didn't slow the AI down when timed against the previous design.
