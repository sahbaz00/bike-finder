import hashlib
import os
import pickle
import re
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(os.environ.get("DATA_DIR", "data"))         # on the Space: /data (the bucket)
LISTINGS = DATA / "listings.csv"
IMG_DIR = DATA / "images"
CACHE = DATA / "embed_cache.pkl"
DEVICE = os.environ.get("DEVICE") or None               # "cpu" on the Space, auto elsewhere
CACHE_READONLY = os.environ.get("CACHE_READONLY") == "1"  # Space: keep new embeddings in memory only
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
TEXT_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"   # German + English text
IMAGE_MODEL = "clip-ViT-B-32"                          # image similarity

WEIGHTS = {"attr": 0.3, "text": 0.3, "img": 0.4}       # final ranking weights
ATTR_WEIGHTS = {"brand": 0.30, "model": 0.20, "frame_size": 0.15,
                "color": 0.15, "wheel_size": 0.10, "city": 0.10}
SHORTLIST_N = 30                                       # how many listings reach the image model


# ------------------------------------------------------------ small helpers
def clean(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    x = str(x).strip()
    return x or None


def truthy(v):
    return v is True or str(v).strip().lower() == "true"


def tokens(s):
    s = clean(s)
    if not s:
        return set()
    return {t for t in re.findall(r"[a-z0-9äöüß]+", s.lower()) if len(t) > 1 or t.isdigit()}


def norm_size(s):
    s = clean(s)
    return re.sub(r"\s|cm", "", s.lower()) if s else None


def wheel_number(s):
    s = clean(s)
    m = re.search(r"\d{2}(?:[.,]\d)?", s) if s else None
    return m.group().replace(",", ".") if m else None


def photo_paths(art_id):
    d = IMG_DIR / str(art_id)
    if not d.exists():
        return []
    return [str(p) for p in sorted(d.glob("*")) if p.suffix.lower() in IMG_EXT]


# ------------------------------------------------------------ data
def load_listings():
    df = pd.read_csv(LISTINGS, dtype=str)
    for c in ["title", "brand", "maker", "model", "color", "frame_size", "wheel_size",
              "city", "description", "url", "price", "active", "has_details", "published"]:
        if c not in df:
            df[c] = None
    df = df[df["has_details"].apply(truthy)].copy()
    df["id"] = df["id"].astype(int)
    df["published"] = pd.to_datetime(df["published"], errors="coerce")
    df = df[df["published"].notna()]
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["active"] = df["active"].apply(lambda v: str(v).strip().lower() != "false")
    df["brand_clean"] = df["maker"].fillna(df["brand"])
    df["photos"] = df["id"].apply(photo_paths)
    return df.reset_index(drop=True)


def listing_text(r):
    return f"{clean(r.title) or ''}. {clean(r.model) or ''}. {(clean(r.description) or '')[:1500]}"


def profile_text(p):
    parts = [clean(p.get("brand")), clean(p.get("model")), clean(p.get("description"))]
    return ". ".join(x for x in parts if x)


# ------------------------------------------------------------ embeddings (cached)
class Embedder:
    def __init__(self):
        self.cache = pickle.load(open(CACHE, "rb")) if CACHE.exists() else {}
        self._txt = None
        self._img = None

    def save(self):
        if CACHE_READONLY:
            return
        pickle.dump(self.cache, open(CACHE, "wb"))

    def text(self, texts):
        keys = ["t:" + hashlib.md5(t.encode()).hexdigest() for t in texts]
        todo = {k: t for k, t in zip(keys, texts) if k not in self.cache}
        if todo:
            if self._txt is None:
                from sentence_transformers import SentenceTransformer
                self._txt = SentenceTransformer(TEXT_MODEL, device=DEVICE)
            vecs = self._txt.encode(list(todo.values()), batch_size=32,
                                    normalize_embeddings=True,
                                    show_progress_bar=len(todo) > 50)
            for k, v in zip(todo.keys(), vecs):
                self.cache[k] = v
            self.save()
        return np.array([self.cache[k] for k in keys])

    def images(self, paths):
        paths = list(dict.fromkeys(str(p) for p in paths))
        todo = [p for p in paths if "i:" + p not in self.cache]
        if todo:
            from PIL import Image
            from sentence_transformers import SentenceTransformer
            if self._img is None:
                self._img = SentenceTransformer(IMAGE_MODEL, device=DEVICE)
            for s in range(0, len(todo), 32):
                batch, ok = [], []
                for p in todo[s:s + 32]:
                    try:
                        im = Image.open(p).convert("RGB")
                        im.thumbnail((512, 512))
                        batch.append(im)
                        ok.append(p)
                    except Exception as e:
                        print("  cannot open", p, e)
                if batch:
                    vecs = self._img.encode(batch, batch_size=16, convert_to_numpy=True,
                                            normalize_embeddings=True)
                    for p, v in zip(ok, vecs):
                        self.cache["i:" + p] = v
            self.save()
        return {p: self.cache["i:" + p] for p in paths if "i:" + p in self.cache}


class Corpus:
    """All listings with details + their text embeddings. Image embeddings are made on demand."""

    def __init__(self):
        self.df = load_listings()
        self.emb = Embedder()
        self.T = self.emb.text([listing_text(r) for r in self.df.itertuples()])
        self.photos = {int(i): p for i, p in zip(self.df["id"], self.df["photos"])}
        print(f"corpus ready: {len(self.df)} listings, "
              f"{sum(1 for p in self.photos.values() if p)} with photos on disk")


# ------------------------------------------------------------ scoring
def attribute_score(p, r):
    """0..1 from plain rules. Fields missing on either side are skipped (neutral), not punished."""
    got = tot = 0.0

    def add(key, s):
        nonlocal got, tot
        if s is not None:
            got += ATTR_WEIGHTS[key] * s
            tot += ATTR_WEIGHTS[key]

    pb, lb = clean(p.get("brand")), clean(r.brand_clean)
    if pb and lb:
        pb, lb = pb.lower(), lb.lower()
        add("brand", 1.0 if (pb in lb or lb in pb) else 0.0)

    pm = tokens(p.get("model"))
    lm = tokens(f"{clean(r.model) or ''} {clean(r.title) or ''}")
    if pm and lm:
        add("model", len(pm & lm) / len(pm))

    pc, lc = tokens(p.get("color")), tokens(r.color)
    if pc and lc:
        add("color", len(pc & lc) / len(pc))

    pf, lf = norm_size(p.get("frame_size")), norm_size(r.frame_size)
    if pf and lf:
        add("frame_size", 1.0 if pf == lf else 0.0)

    pw, lw = wheel_number(p.get("wheel_size")), wheel_number(r.wheel_size)
    if pw and lw:
        add("wheel_size", 1.0 if pw == lw else 0.0)

    pcity, lcity = clean(p.get("city")), clean(r.city)
    if pcity and lcity:
        pcity, lcity = pcity.lower(), lcity.lower()
        add("city", 1.0 if (pcity in lcity or lcity in pcity) else 0.0)

    return got / tot if tot else 0.5


def minmax(x):
    x = np.asarray(x, dtype=float)
    if np.all(np.isnan(x)):
        return np.zeros_like(x)
    x = np.where(np.isnan(x), np.nanmin(x), x)
    r = x.max() - x.min()
    return (x - x.min()) / r if r > 1e-9 else np.zeros_like(x)


def blend(d, weights):
    """Weighted sum of min-max scaled columns. Columns that are entirely missing are skipped."""
    num, den = np.zeros(len(d)), 0.0
    for col, w in weights.items():
        if w <= 0 or col not in d or d[col].isna().all():
            continue
        num += w * minmax(d[col].values)
        den += w
    return num / den if den else num


def search(profile, corpus, weights=None, shortlist_n=SHORTLIST_N, only_active=True):
    """profile keys: theft_date, brand, model, color, frame_size, wheel_size, city,
    description, photos (list of file paths). Everything except theft_date is optional.
    Returns every candidate that passed the date filter with all scores."""
    w = {**WEIGHTS, **(weights or {})}
    df = corpus.df

    # 1) hard filter: the only rule allowed to remove listings
    mask = np.ones(len(df), dtype=bool)
    if profile.get("theft_date"):
        mask &= (df["published"] >= pd.Timestamp(profile["theft_date"])).values
    if only_active:
        mask &= df["active"].values
    idx = np.flatnonzero(mask)
    pool = df.iloc[idx]
    out = pool[["id", "title", "brand_clean", "price", "city", "published", "url"]].reset_index(drop=True)
    if out.empty:
        return out

    # 2) attribute score  3) text score (kept as numbers, nothing removed here)
    out["attr"] = [attribute_score(profile, r) for r in pool.itertuples()]
    q = profile_text(profile)
    out["text"] = corpus.T[idx] @ corpus.emb.text([q])[0] if q else np.nan

    # 4) shortlist
    out["stage1"] = blend(out, {"attr": w["attr"], "text": w["text"]})
    out = out.sort_values("stage1", ascending=False, kind="stable").reset_index(drop=True)
    out["in_shortlist"] = out.index < shortlist_n

    # 5) image score, only for the shortlist
    out["img"] = np.nan
    owner_paths = [str(p) for p in (profile.get("photos") or [])]
    if owner_paths and w["img"] > 0:
        owner = corpus.emb.images(owner_paths)
        sl_ids = [int(i) for i in out.loc[out["in_shortlist"], "id"]]
        ivec = corpus.emb.images([p for i in sl_ids for p in corpus.photos.get(i, [])])
        if owner:
            O = np.array(list(owner.values()))
            hidden = set(owner_paths)        # a listing's own copy of the owner's photo never counts
            scores = {}
            for i in sl_ids:
                vs = [ivec[p] for p in corpus.photos.get(i, []) if p in ivec and p not in hidden]
                # for each owner photo take its best match in the listing, then average
                scores[i] = float((O @ np.array(vs).T).max(axis=1).mean()) if vs else np.nan
            sl = out["in_shortlist"]
            out.loc[sl, "img"] = out.loc[sl, "id"].map(scores).values

    # 6) final score inside the shortlist
    out["final"] = np.nan
    sl = out["in_shortlist"]
    out.loc[sl, "final"] = blend(out[sl], {"attr": w["attr"], "text": w["text"], "img": w["img"]})
    return out


def top_results(out, k=10):
    return out[out["in_shortlist"]].sort_values("final", ascending=False).head(k).reset_index(drop=True)


if __name__ == "__main__":
    c = Corpus()
    print("published range:", c.df["published"].min(), "->", c.df["published"].max())
    print("listings with >=4 photos:", sum(1 for p in c.photos.values() if len(p) >= 4))