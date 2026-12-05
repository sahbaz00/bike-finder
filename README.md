
# Bike Finder

Pipeline and app for collecting, describing, scoring, and matching bike listings and photos, including a Streamlit app, Hugging Face Space files, and evaluation/summary artifacts.

## Project Structure

- `src/` — Pipeline scripts (`inspect_bikemarkt.py`, `inspect_listing.py`, `collect.py`, `photos.py`, `describe_data.py`, `score.py`, `evaluate.py`, `app.py`).
- `space/` — Hugging Face Space app (`app.py`, `score.py`, `requirements.txt`).
- `report_figures/` — Summary plots and missing-value outputs (`listings_by_year.png`, `price_distribution.png`, `missing_values.png`, `missing_values.csv`).
- `data/` — Discovery snapshots, CSVs, and cache files (with `data/images/` and `data/raw/` excluded via `.gitignore`).

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r space/requirements.txt
```
