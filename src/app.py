import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import streamlit as st

from score import Corpus, SHORTLIST_N, search, top_results, wheel_number

st.set_page_config(page_title="Stolen bike finder", layout="wide")
PROFILES = Path("data/profiles")
PROFILES.mkdir(parents=True, exist_ok=True)


@st.cache_resource(show_spinner="Loading listings and models (the first time takes a few minutes)...")
def get_corpus():
    return Corpus()


def fmt(x):
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.2f}"


corpus = get_corpus()
df = corpus.df

brands = df["brand_clean"].dropna().value_counts().head(80).index.tolist()
colors = [c for c, _ in Counter(t.strip() for v in df["color"].dropna()
                                for t in re.split(r"[/,]", v) if t.strip()).most_common(30)]
frames = df["frame_size"].dropna().str.strip().value_counts().head(25).index.tolist()
wheels = df["wheel_size"].map(wheel_number).dropna().value_counts().index.tolist()

st.title("Stolen bike finder")
st.caption(f"Searches {len(df):,} collected Bikemarkt listings. The result is a list of leads, not proof.")

with st.form("profile"):
    c1, c2 = st.columns(2)
    with c1:
        theft = st.date_input("Date of theft *", value=date.today() - timedelta(days=30),
                              max_value=date.today())
        brand = st.selectbox("Brand", [""] + brands)
        model = st.text_input("Model")
        color_sel = st.multiselect("Color(s)", colors)
    with c2:
        frame = st.selectbox("Frame size", [""] + frames)
        wheel = st.selectbox("Wheel size (inch)", [""] + wheels)
        city = st.text_input("City (where you think it may be sold)")
        frame_no = st.text_input("Frame number (not searched, kept to confirm a match later)")
    description = st.text_area("Describe the bike in your own words (parts, stickers, scratches, upgrades)",
                               height=130)
    uploads = st.file_uploader("Photos of your bike (1-6)", type=["jpg", "jpeg", "png", "webp"],
                               accept_multiple_files=True)
    only_active = st.checkbox("Only listings that are still online", value=True)
    submitted = st.form_submit_button("Find candidates")

if submitted:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = PROFILES / stamp
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for k, f in enumerate(uploads[:6]):
        p = folder / f"owner_{k:02d}{Path(f.name).suffix.lower() or '.jpg'}"
        p.write_bytes(f.getbuffer())
        paths.append(str(p))
    profile = {"theft_date": theft.isoformat(), "brand": brand, "model": model,
               "color": "/".join(color_sel), "frame_size": frame, "wheel_size": wheel,
               "city": city, "description": description, "photos": paths, "frame_number": frame_no}
    (folder / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=1))

    with st.spinner("Searching..."):
        out = search(profile, corpus, only_active=only_active)

    if out.empty:
        st.warning("No listings were published after the theft date.")
        st.stop()

    st.subheader("How the search narrowed down")
    a, b, c = st.columns(3)
    a.metric("All listings", f"{len(df):,}")
    b.metric("After the date filter", f"{len(out):,}")
    c.metric("Compared by the image model", min(SHORTLIST_N, len(out)))

    if paths:
        st.subheader("Your photos")
        st.image(paths, width=150)

    res = top_results(out, 10)
    st.subheader("Most likely matches")
    st.caption("Scores are relative to the other candidates in this search (0 = weakest, 1 = strongest).")
    for rank, r in enumerate(res.itertuples(), 1):
        with st.container(border=True):
            left, right = st.columns([2, 3])
            with left:
                st.markdown(f"### #{rank} [{r.title}]({r.url})")
                price = "price n/a" if np.isnan(r.price) else f"{r.price:,.0f} €"
                st.write(f"**{price}** · {r.city} · published {r.published:%d %b %Y}")
                st.write(f"Overall **{fmt(r.final)}** · attributes {fmt(r.attr)} · "
                         f"text {fmt(r.text)} · images {fmt(r.img)}")
            with right:
                imgs = corpus.photos.get(int(r.id), [])[:4]
                if imgs:
                    st.image(imgs, width=150)

    st.info("These are leads, not proof. Compare the photos carefully, ask the seller for a photo of "
            "the frame number, and involve the police before any meeting or purchase.")