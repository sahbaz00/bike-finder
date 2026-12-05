import random
import re
import sys

import numpy as np
import pandas as pd

from score import Corpus, clean, search, WEIGHTS

N = int(sys.argv[1]) if len(sys.argv) > 1 else 40
W = dict(zip(["attr", "text", "img"], map(float, sys.argv[2].split(",")))) if len(sys.argv) > 2 else WEIGHTS
SRC = {"brand": "brand_clean", "model": "model", "color": "color",
       "frame_size": "frame_size", "wheel_size": "wheel_size", "city": "city"}


def make_sim_profile(row, df, rng, p_blank=0.25, p_wrong=0.10):
    """Simulate an owner: some fields unknown, some wrong, half the description, other photos."""
    prof = {}
    for f, col in SRC.items():
        u = rng.random()
        if u < p_blank:
            prof[f] = None                                              # owner doesn't know
        elif u < p_blank + p_wrong:
            prof[f] = clean(df.iloc[rng.randrange(len(df))][col])       # owner/seller got it wrong
        else:
            prof[f] = clean(getattr(row, col))
    sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", clean(row.description) or "") if s.strip()]
    prof["description"] = " ".join(rng.sample(sents, max(1, len(sents) // 2))) if sents else ""
    prof["photos"] = list(row.photos)[0::2]            # owner's photos = every other photo
    prof["theft_date"] = row.published - pd.Timedelta(days=30)
    return prof


def rank_in(d, col, tid):
    """Rank of the true listing; ties count as the average position (no optimistic bias)."""
    d = d[d[col].notna()]
    hit = d.loc[d["id"] == tid, col]
    if hit.empty:
        return None
    v = hit.iloc[0]
    return float(1 + (d[col] > v).sum() + 0.5 * ((d[col] == v).sum() - 1))


VARIANTS = [
    ("attributes only", "attr", "pool"),
    ("text only", "text", "pool"),
    ("attributes + text", "stage1", "pool"),
    ("images only (on the shortlist)", "img", "shortlist"),
    ("full system (shortlist + images)", "final", "shortlist"),
]

corpus = Corpus()
rng = random.Random(7)
eligible = [r for r in corpus.df.itertuples()
            if len(r.photos) >= 4 and len(clean(r.description) or "") >= 60]
targets = rng.sample(eligible, min(N, len(eligible)))
print(f"{len(targets)} simulated thefts, weights {W}")

ranks = {name: [] for name, _, _ in VARIANTS}
in_shortlist, pool_sizes = [], []
for n, t in enumerate(targets, 1):
    prof = make_sim_profile(t, corpus.df, rng)
    out = search(prof, corpus, weights=W, only_active=False)
    sl = out[out["in_shortlist"]]
    pool_sizes.append(len(out))
    in_shortlist.append(bool((sl["id"] == t.id).any()))
    for name, col, scope in VARIANTS:
        ranks[name].append(rank_in(out if scope == "pool" else sl, col, t.id))
    if n % 5 == 0 or n == len(targets):
        print(f"  {n}/{len(targets)} done")

rows = []
for name, rs in ranks.items():
    top = lambda k: 100 * sum(1 for x in rs if x is not None and x <= k) / len(rs)
    rows.append({"method": name, "top1 %": top(1), "top5 %": top(5), "top10 %": top(10),
                 "MRR": sum(1 / x for x in rs if x) / len(rs)})
res = pd.DataFrame(rows).round(2)
print(f"\n~{int(np.mean(pool_sizes))} candidates per search after the date filter")
print(f"true listing reaches the shortlist: {100 * np.mean(in_shortlist):.0f}%\n")
print(res.to_string(index=False))
res.to_csv("data/eval_summary.csv", index=False)
pd.DataFrame(ranks, index=[t.id for t in targets]).to_csv("data/eval_ranks.csv")