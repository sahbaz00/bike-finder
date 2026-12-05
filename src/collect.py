import json
import os
import random
import re
import sys
import time
from datetime import date
from html import unescape
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE = "https://bikemarkt.mtb-news.de"
H = {"User-Agent": "Mozilla/5.0 (university web-scraping course project)"}
CATEGORY = "/category/208-komplettbikes"
TODAY = date.today().isoformat()
LIST_DIR = Path("data/raw/list_pages")              # latest raw copy, overwritten each crawl
CACHE_HOURS = 6                                     # reuse a saved page only if younger than this
ART_DIR = Path("data/raw/articles")                 # one saved HTML per listing
IMG_DIR = Path("data/images")                       # one folder per listing id
MASTER = Path("data/listings.csv")
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
for d in (ART_DIR, IMG_DIR):
    d.mkdir(parents=True, exist_ok=True)

COLS = ["id", "url", "title", "brand", "price", "condition", "seller", "commercial",
        "card_photos", "first_seen", "last_seen", "active", "published", "city", "country",
        "maker", "model", "year", "color", "frame_size", "wheel_size", "material", "weight",
        "travel_front", "travel_rear", "gears", "pickup", "quantity", "views", "ends",
        "description", "spec_text", "has_details", "thumb"]

LABELS = {
    "Hersteller": "maker", "Modell": "model", "Zustand": "condition", "Land": "country",
    "Abholung": "pickup", "Ort": "city", "Gewicht": "weight", "Farbe": "color",
    "Rahmengröße": "frame_size", "Federweg vorn": "travel_front",
    "Federweg hinten": "travel_rear", "Laufradgröße": "wheel_size", "Material": "material",
    "Gänge": "gears", "Angesehen": "views", "Veröffentlicht": "published",
    "Endet": "ends", "Anzahl": "quantity", "Baujahr": "year",
}
MONTHS = {"jan": 1, "feb": 2, "mär": 3, "apr": 4, "mai": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "okt": 10, "nov": 11, "dez": 12}
ART = re.compile(r"^(?:https://bikemarkt\.mtb-news\.de)?/article/(\d+)-")

session = requests.Session()
session.headers.update(H)


# ------------------------------------------------------------ helpers
def get(url, delay=(1.5, 2.5), **kw):
    """Polite GET: random pause, retries, backs off if the server complains."""
    time.sleep(random.uniform(*delay))
    for attempt in range(3):
        try:
            r = session.get(url, timeout=25, **kw)
            if r.status_code == 429 or r.status_code >= 500:
                print("  server says", r.status_code, "- backing off")
                time.sleep(30 * (attempt + 1))
                continue
            return r
        except requests.RequestException as e:
            print("  request error:", e)
            time.sleep(10)
    return None


def is_true(v):
    return v is True or str(v).lower() == "true"


def photo_files(art_id):
    d = IMG_DIR / str(art_id)
    return sorted(p for p in d.glob("*") if p.suffix.lower() in IMG_EXT) if d.exists() else []


def load_master():
    if not MASTER.exists():
        return {}
    df = pd.read_csv(MASTER)
    return {int(r["id"]): {k: v for k, v in r.items() if not (isinstance(v, float) and pd.isna(v))}
            for r in df.to_dict("records")}


def save_master(recs):
    df = pd.DataFrame(list(recs.values()))
    cols = [c for c in COLS if c in df.columns] + [c for c in df.columns if c not in COLS]
    tmp = MASTER.with_suffix(".tmp")
    df[cols].sort_values("id", ascending=False).to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, MASTER)          # atomic: readers never see a half-written file


# ------------------------------------------------------------ list pages
def parse_list_page(html):
    soup = BeautifulSoup(html, "lxml")
    cards = {}
    for a in soup.find_all("a", href=ART):
        art_id = ART.match(a["href"]).group(1)
        if art_id in cards:
            continue
        node = a
        while node.parent is not None:
            ids = {ART.match(x["href"]).group(1) for x in node.parent.find_all("a", href=ART)}
            if len(ids) > 1:
                break
            node = node.parent
        cards[art_id] = (node, a["href"].split("?")[0])
    rows = []
    for art_id, (node, href) in cards.items():
        lines = [l.strip() for l in node.get_text("\n").split("\n") if l.strip()]
        text = " | ".join(lines)
        num = int(lines[0]) if lines and lines[0].isdigit() else None
        title = max((x.get_text(" ", strip=True) for x in node.find_all("a", href=ART)),
                    key=len, default="")
        brand = next((l for l in lines if not l.isdigit()), None)
        m = re.search(r"(\d{1,3}(?:\.\d{3})*(?:,\d+)?)\s*€", text)
        price = float(m.group(1).replace(".", "").replace(",", ".")) if m else None
        seller_tag = node.find("a", href=re.compile(r"/user/\d+"))
        seller = seller_tag.get_text(strip=True) if seller_tag else None
        condition = None
        if seller and seller in lines:
            rest = lines[lines.index(seller) + 1:]
            condition = rest[0] if rest else None
        img = node.find("img")
        rows.append({"id": int(art_id),
                     "url": href if href.startswith("http") else BASE + href,
                     "card_photos": num, "title": title, "brand": brand, "price": price,
                     "condition": condition, "seller": seller,
                     "commercial": "Gewerblich" in text,
                     "thumb": img.get("src") if img else None})
    return rows


def cmd_index(max_pages=None):
    """Crawl the list pages, add NEW listings, refresh last_seen, flag disappeared ones."""
    recs = load_master()
    before = len(recs)
    LIST_DIR.mkdir(parents=True, exist_ok=True)
    seen, complete, p = set(), False, 0
    while max_pages is None or p < max_pages:
        p += 1
        f = LIST_DIR / f"page_{p:03d}.html"
        fresh = f.exists() and (time.time() - f.stat().st_mtime) < CACHE_HOURS * 3600
        if fresh:
            html = f.read_text(encoding="utf-8")
        else:
            r = get(f"{BASE}{CATEGORY}?page={p}")
            if r is not None and r.status_code == 404:
                complete = True
                print("page", p, "does not exist: end of list")
                break
            if r is None or r.status_code != 200:
                print("page", p, "failed - stopping (nothing will be marked inactive)")
                break
            html = r.text
            f.write_text(html, encoding="utf-8")
        rows = parse_list_page(html)
        if not rows:
            complete = True
            print("page", p, "is empty: end of list")
            break
        new = 0
        for row in rows:
            i = row["id"]
            seen.add(i)
            if i not in recs:
                recs[i] = {}
                new += 1
            recs[i].update(row)
            recs[i].setdefault("first_seen", TODAY)
            recs[i]["last_seen"] = TODAY
            recs[i]["active"] = True
        print(f"page {p}: {len(rows)} cards, {new} new")
    gone = 0
    if complete:                      # only trust "disappeared" after a full crawl
        for i, r in recs.items():
            if i not in seen and is_true(r.get("active", True)):
                r["active"] = False
                gone += 1
    save_master(recs)
    print(f"\nNEW listings this run: {len(recs) - before} | no longer listed: {gone} "
          f"| total in master table: {len(recs)}")


# ------------------------------------------------------------ detail pages
def parse_de_date(s):
    m = re.match(r"(\d{1,2})\.\s*([A-Za-zäÄ]+)\.?\s*(\d{4})(?:\s+(\d{1,2}):(\d{2}))?", s or "")
    if not m:
        return None
    month = MONTHS.get(m.group(2)[:3].lower())
    if not month:
        return None
    return (f"{int(m.group(3)):04d}-{month:02d}-{int(m.group(1)):02d}"
            f"T{int(m.group(4) or 0):02d}:{int(m.group(5) or 0):02d}")


def parse_article(html):
    soup = BeautifulSoup(html, "lxml")
    rec = {}
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.get_text(), strict=False)
        except Exception:
            continue
        if isinstance(data, dict) and data.get("@type") == "Product":
            rec["description"] = data.get("description", "")
            break
    lines = [l.strip() for l in soup.get_text("\n").split("\n") if l.strip()]
    start = next((i for i, l in enumerate(lines) if l == "Hersteller"), 0)
    end = next((i for i, l in enumerate(lines)
                if i > start and l.startswith("Artikel melden")), len(lines))
    block = lines[start:end]
    i = 0
    while i < len(block) - 1:
        key = LABELS.get(block[i])
        if key and block[i + 1] not in LABELS:
            rec[key] = block[i + 1]
            i += 2
        else:
            i += 1
    rec["spec_text"] = " | ".join(block[:80])
    rec["published"] = parse_de_date(rec.get("published"))
    v = re.search(r"\d+", rec.get("views", "") or "")
    rec["views"] = int(v.group()) if v else None
    return {k: (unescape(v) if isinstance(v, str) else v) for k, v in rec.items()}


def article_html(art_id, url):
    """Saved page if we have it, otherwise download it once and save it."""
    f = ART_DIR / f"{art_id}.html"
    if f.exists():
        return f.read_text(encoding="utf-8")
    r = get(url)
    if r is None or r.status_code != 200:
        return None
    f.write_text(r.text, encoding="utf-8")
    return r.text


def cmd_details(limit=None):
    """Fetch details ONLY for listings that don't have them yet."""
    recs = load_master()
    if not recs:
        sys.exit("master table is empty - run: python src/collect.py index")
    todo = [i for i, r in recs.items() if not is_true(r.get("has_details"))]
    # saved pages first (free), then the newest listings
    todo.sort(key=lambda i: (not (ART_DIR / f"{i}.html").exists(), -i))
    if limit:
        todo = todo[:limit]
    print(f"{len(todo)} listings need details")
    try:
        for n, art_id in enumerate(todo, 1):
            html = article_html(art_id, recs[art_id]["url"])
            if html is None:
                print(f"[{n}/{len(todo)}] FAILED {art_id} (removed? will retry next run)")
                continue
            recs[art_id].update(parse_article(html))
            recs[art_id]["has_details"] = True
            if n % 10 == 0 or n == len(todo):
                r = recs[art_id]
                print(f"[{n}/{len(todo)}] {art_id} {r.get('maker')} | {r.get('city')} | {r.get('published')}")
            if n % 25 == 0:
                save_master(recs)
    finally:
        save_master(recs)
        print("saved", MASTER)


# ------------------------------------------------------------ status
def cmd_status():
    recs = load_master()
    if not recs:
        print("master table is empty")
        return
    df = pd.DataFrame(list(recs.values()))
    det = df[df["has_details"].apply(is_true)] if "has_details" in df else df.iloc[0:0]
    print("listings in master table :", len(df))
    if "active" in df:
        print("currently active         :", int(df["active"].apply(is_true).sum()))
    print("with details             :", len(det))
    print("with photos on disk      :", sum(1 for i in df["id"] if photo_files(i)))
    if "first_seen" in df:
        print("\nfirst_seen per day:\n", df["first_seen"].value_counts().sort_index().to_string())
    if len(det):
        print("\npublished range:", det["published"].min(), "->", det["published"].max())
        cols = [c for c in ["maker", "model", "city", "color", "frame_size", "wheel_size",
                            "published", "description"] if c in det]
        print("\nmissing values among listings with details:\n", det[cols].isna().sum().to_string())


if __name__ == "__main__":
    a = sys.argv[1:]
    cmd = a[0] if a else "status"
    if cmd == "index":
        cmd_index(int(a[1]) if len(a) > 1 else None)
    elif cmd == "details":
        cmd_details(int(a[1]) if len(a) > 1 else None)
    else:
        cmd_status()