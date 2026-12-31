// Where the website downloads the models from. After uploading the files in upload/ to Hugging Face, set this to
// https://huggingface.co/YOUR_NAME/YOUR_MODEL/resolve/VERSION, where VERSION is the 40-character commit code.
// Don't use "main" as the version, or a later upload could change the site without warning.
export const MODEL_HOME = 'https://huggingface.co/ArnavM05/text-to-sql-duckdb/resolve/13f22280a8e5d886229fc6b03b651dc09d3881a6'

// "right" is the score out of 100 on the 150 final questions in training/RESULTS.md.
export const MODELS = {
  fast: { label: 'Fast', file: 'text-to-sql-0.5b-q4_k_m.gguf', megabytes: 398, right: 73, note: 'Best for phones, older laptops and wide files.' },
  accurate: { label: 'More accurate', file: 'text-to-sql-1.5b-q4_k_m.gguf', megabytes: 986, right: 78, note: 'Works on most laptops.' },
  best: { label: 'Best accuracy', file: 'text-to-sql-4b-q4_k_m.gguf', megabytes: 2741, right: 88, note: 'Slower. Needs a laptop or computer, ideally with 16 GB of memory.' },
}

export type ModelKey = keyof typeof MODELS
