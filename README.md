
# Bike Finder

A pipeline and app for collecting, describing, scoring, and matching bike listings and photos, plus a Streamlit app and Hugging Face Space deployment.

## Project Structure

- `src/` — Core pipeline scripts (`inspect_bikemarkt.py`, `inspect_listing.py`, `collect.py`, `photos.py`, `describe_data.py`, `score.py`, `evaluate.py`, `app.py`).
- `space/` — App files for Hugging Face Space (`app.py`, `score.py`, `requirements.txt`).
- `report_figures/` — Summary plots and missing-value report (`listings_by_year.png`, `price_distribution.png`, `missing_values.png`, `missing_values.csv`).
- `data/` — Local raw HTML snapshots, downloaded images, master CSV, caches, and evaluation outputs (git-ignored).

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r space/requirements.txt
```
