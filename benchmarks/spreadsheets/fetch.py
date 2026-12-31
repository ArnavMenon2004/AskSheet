"""Download the real spreadsheets used by the spreadsheet test, from fixed versions of two open collections."""
import json, os, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPOS = {
    "538": "https://raw.githubusercontent.com/fivethirtyeight/data/4c1ff5e3aef1816ae04af63218015066e186c147/",
    "tt": "https://raw.githubusercontent.com/rfordatascience/tidytuesday/8383fa7db0259757228a67dbe7847a4df3fc64ad/data/",
}


def get(job):
    group, repo, path = job
    to = os.path.join(HERE, group, os.path.basename(path))
    if not os.path.exists(to):
        with urllib.request.urlopen(REPOS[repo] + path, timeout=60) as r:
            data = r.read()
        with open(to, "wb") as f:
            f.write(data)
    return f"{group}/{os.path.basename(path)}: {os.path.getsize(to) // 1024} KB"


if __name__ == "__main__":
    with open(os.path.join(HERE, "files.json"), encoding="utf-8") as f:
        files = json.load(f)
    jobs = [(g, *x.split(":", 1)) for g in files for x in files[g]]
    with ThreadPoolExecutor(8) as pool:
        print("\n".join(pool.map(get, jobs)))
