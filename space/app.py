import os

os.environ.setdefault("DATA_DIR", "/data")     # the mounted bucket
os.environ.setdefault("DEVICE", "cpu")
os.environ.setdefault("CACHE_READONLY", "1")

import re
from collections import Counter
from datetime import date, timedelta

import gradio as gr
import pandas as pd

try:                                           # ZeroGPU Spaces expect a @spaces.GPU function
    import spaces
    gpu = spaces.GPU
except Exception:
    def gpu(f):
        return f

from score import SHORTLIST_N, Corpus, search, top_results, wheel_number

corpus = Corpus()
df = corpus.df

brands = df["brand_clean"].dropna().value_counts().head(80).index.tolist()
colors = [c for c, _ in Counter(t.strip() for v in df["color"].dropna()
                                for t in re.split(r"[/,]", v) if t.strip()).most_common(30)]
frames = df["frame_size"].dropna().str.strip().value_counts().head(25).index.tolist()
wheels = df["wheel_size"].map(wheel_number).dropna().value_counts().index.tolist()


def fmt(x):
    return "n/a" if x is None or pd.isna(x) else f"{x:.2f}"


@gpu
def run_search(theft_date, brand, model, colors_sel, frame, wheel, city,
               frame_no, description, files, only_active):
    brand = (brand or "").strip()
    if not brand:
        return "Please enter the **brand** of the bike. Without it the search has nothing to start from.", []
    try:
        theft = pd.Timestamp(str(theft_date).strip())
    except Exception:
        return "Please enter the theft date as YYYY-MM-DD.", []
    paths = [f if isinstance(f, str) else getattr(f, "name", str(f)) for f in (files or [])][:6]
    profile = {"theft_date": theft, "brand": brand, "model": (model or "").strip(),
               "color": "/".join(colors_sel or []), "frame_size": (frame or "").strip(),
               "wheel_size": (wheel or "").strip(), "city": (city or "").strip(),
               "description": (description or "").strip(), "photos": paths}
    out = search(profile, corpus, only_active=only_active)
    if out.empty:
        return "No listings were published after the theft date.", []

    used_images = bool(out["img"].notna().any())
    n = min(SHORTLIST_N, len(out))
    if used_images:
        how = f"the best **{n}** were compared with your photos by the image model."
    else:
        how = (f"the best **{n}** were ranked by attributes and description only "
               "(no photos were uploaded, so the images were not used).")
    res = top_results(out, 10)
    lines = [f"**{len(df):,}** listings searched, **{len(out):,}** published after the theft date; {how}",
             "Scores are relative to the other candidates (0 = weakest, 1 = strongest).", ""]
    gallery = []
    for rank, r in enumerate(res.itertuples(), 1):
        title = str(r.title).replace("[", "(").replace("]", ")")
        price = "price n/a" if pd.isna(r.price) else f"{r.price:,.0f} €"
        lines.append(f"**#{rank} [{title}]({r.url})**  \n"
                     f"{price} · {r.city} · published {r.published:%d %b %Y}  \n"
                     f"Overall {fmt(r.final)} · attributes {fmt(r.attr)} · "
                     f"text {fmt(r.text)} · images {fmt(r.img)}\n")
        ph = corpus.photos.get(int(r.id), [])
        if ph:
            gallery.append((ph[0], f"#{rank} {title}"))
    return "\n".join(lines), gallery


with gr.Blocks(title="Stolen bike finder") as demo:
    gr.Markdown("# Stolen bike finder\n"
                f"Searches {len(df):,} collected Bikemarkt listings. The result is a list of leads, not proof.")
    with gr.Row():
        with gr.Column():
            theft = gr.Textbox(label="Date of theft * (YYYY-MM-DD)",
                               value=(date.today() - timedelta(days=30)).isoformat())
            brand = gr.Dropdown(brands, label="Brand * (pick from the list or type your own)",
                                value=None, allow_custom_value=True)
            model = gr.Textbox(label="Model")
            colors_in = gr.Dropdown(colors, multiselect=True, label="Color(s) (pick or type your own)",
                                    allow_custom_value=True)
        with gr.Column():
            frame = gr.Dropdown(frames, label="Frame size (pick or type your own)", value=None,
                                allow_custom_value=True)
            wheel = gr.Dropdown(wheels, label="Wheel size in inch (pick or type your own)", value=None,
                                allow_custom_value=True)
            city = gr.Textbox(label="City (where you think it may be sold)")
            frame_no = gr.Textbox(label="Frame number (not searched, for confirming a match later)")
    description = gr.Textbox(lines=5, label="Describe the bike in your own words "
                                            "(parts, stickers, scratches, upgrades)")
    files = gr.File(label="Photos of your bike (1-6)", file_count="multiple",
                    file_types=["image"], type="filepath")
    only_active = gr.Checkbox(value=True, label="Only listings that are still online")
    btn = gr.Button("Find candidates", variant="primary")
    summary = gr.Markdown()
    gallery = gr.Gallery(label="Photos of the top matches", columns=5, height="auto")
    gr.Markdown("These are leads, not proof. Compare the photos carefully, ask the seller for a photo "
                "of the frame number, and involve the police before any meeting or purchase.")
    btn.click(run_search,
              [theft, brand, model, colors_in, frame, wheel, city, frame_no,
               description, files, only_active],
              [summary, gallery], concurrency_limit=1)

demo.queue().launch(allowed_paths=[os.environ["DATA_DIR"]])