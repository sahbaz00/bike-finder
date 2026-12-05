import re
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

OUT = Path("report_figures")
OUT.mkdir(exist_ok=True)

df = pd.read_csv("data/listings.csv")
det = df[df["has_details"].astype(str).str.lower() == "true"].copy()
det["published"] = pd.to_datetime(det["published"], errors="coerce")
det["price"] = pd.to_numeric(det["price"], errors="coerce")
df["price"] = pd.to_numeric(df["price"], errors="coerce")

print("=== SIZE ===")
print("listings in the table      :", len(df))
print("with details               :", len(det))
print("currently active           :", int((df["active"].astype(str).str.lower() != "false").sum()))
print("published range            :", det["published"].min(), "->", det["published"].max())
print("commercial sellers (share) :", round(df["commercial"].astype(str).str.lower().eq("true").mean() * 100, 1), "%")

print("\n=== PRICE (EUR) ===")
print(df["price"].describe().round(0).to_string())

print("\n=== CONDITION ===")
print(df["condition"].value_counts().head(6).to_string())

print("\n=== TOP 10 BRANDS ===")
print(df["brand"].value_counts().head(10).to_string())

print("\n=== PHOTOS PER LISTING (number shown on the list card) ===")
print(df["card_photos"].describe().round(1).to_string())

fields = ["maker", "model", "city", "color", "frame_size", "wheel_size", "year",
          "weight", "material", "description"]
miss = (det[[f for f in fields if f in det]].isna().mean() * 100).round(1).sort_values()
print("\n=== MISSING VALUES among listings with details (%) ===")
print(miss.to_string())
miss.to_csv(OUT / "missing_values.csv", header=["missing_percent"])

desc = det["description"].fillna("")
words = desc.str.split().str.len()
print("\n=== DESCRIPTIONS (words) ===")
print(words.describe().round(0).to_string())
print("share with fewer than 20 words:", round((words < 20).mean() * 100, 1), "%")

stop = set("und der die das ist ein eine mit für von auf den zu im nicht dem des sich auch als bei oder "
           "wie nur aus nach sind noch wird habe ich mir mein meine zum zur dass kann war hat aber "
           "the and for with this that you are bike rad".split())
c = Counter(w for t in desc for w in re.findall(r"[a-zäöüß]{4,}", t.lower()) if w not in stop)
print("\n=== 15 MOST FREQUENT WORDS IN DESCRIPTIONS ===")
print(", ".join(f"{w} ({n})" for w, n in c.most_common(15)))

# --- figures
fig, ax = plt.subplots(figsize=(6, 3.5))
df["price"].clip(upper=df["price"].quantile(0.99)).dropna().hist(bins=40, ax=ax)
ax.set_xlabel("Price (EUR, top 1% clipped)")
ax.set_ylabel("Listings")
ax.set_title("Price distribution")
fig.tight_layout()
fig.savefig(OUT / "price_distribution.png", dpi=200)

fig, ax = plt.subplots(figsize=(6, 3.5))
det["published"].dt.year.value_counts().sort_index().plot.bar(ax=ax)
ax.set_xlabel("Year published")
ax.set_ylabel("Listings")
ax.set_title("Listings by publication year")
fig.tight_layout()
fig.savefig(OUT / "listings_by_year.png", dpi=200)

fig, ax = plt.subplots(figsize=(6, 3.5))
miss.plot.barh(ax=ax)
ax.set_xlabel("Missing (%)")
ax.set_title("Missing values by field")
fig.tight_layout()
fig.savefig(OUT / "missing_values.png", dpi=200)
print("\nfigures saved in", OUT)