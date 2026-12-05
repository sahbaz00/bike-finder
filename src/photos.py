import re
import sys
import urllib.parse
from urllib.robotparser import RobotFileParser

from collect import ART_DIR, BASE, IMG_DIR, get, is_true, load_master, photo_files, session

IMG_HOST = "https://bikemarkt-images.mtb-news.de"
MAX_PHOTOS = 6
RANK = {"original": 0, "large": 1, "medium": 2, "small": 3}


def photo_urls(html, limit):
    """Distinct photos of THIS listing (not the 'similar items'), biggest size of each."""
    part = re.split(r"Ähnliche Artikel|&Auml;hnliche Artikel", html, maxsplit=1)[0]
    part = urllib.parse.unquote(part)
    best, order = {}, []
    pat = r"bikemarkt-images\.mtb-news\.de/ls/(\d+)/(\d+)/(\d+)-([a-z]+)\.(jpg|jpeg|png|webp)"
    for a, b, pid, size, ext in re.findall(pat, part):
        if pid not in best:
            order.append(pid)
        cur = best.get(pid)
        if cur is None or RANK.get(size, 9) < RANK.get(cur[0], 9):
            best[pid] = (size, f"{IMG_HOST}/ls/{a}/{b}/{pid}-{size}.{ext}")
    return [best[p][1] for p in order][:limit]


def images_allowed():
    try:
        r = session.get(IMG_HOST + "/robots.txt", timeout=15)
    except Exception:
        return True
    if r.status_code != 200:
        return True
    rp = RobotFileParser()
    rp.parse(r.text.splitlines())
    return rp.can_fetch("*", IMG_HOST + "/ls/74/7498/7498800-large.jpg")


def download(art_id):
    html_file = ART_DIR / f"{art_id}.html"
    if not html_file.exists():
        return 0
    urls = photo_urls(html_file.read_text(encoding="utf-8"), MAX_PHOTOS)
    folder = IMG_DIR / str(art_id)
    folder.mkdir(parents=True, exist_ok=True)
    for k, u in enumerate(urls):
        p = folder / f"{k:02d}.{u.rsplit('.', 1)[1]}"
        if p.exists():
            continue
        r = get(u, delay=(0.4, 0.8), headers={"Referer": BASE + "/"})
        if r is None or r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
            continue
        p.write_bytes(r.content)
    if urls and len(photo_files(art_id)) >= len(urls):
        (folder / "done.txt").write_text("ok")          # marks the folder as complete
    return len(photo_files(art_id))


if __name__ == "__main__":
    a = sys.argv[1:]
    recs = load_master()
    if a and a[0] == "ids":
        todo = [int(x) for x in a[1:]]
    else:
        todo = [i for i, r in recs.items()
                if is_true(r.get("has_details")) and not (IMG_DIR / str(i) / "done.txt").exists()]
        todo.sort(reverse=True)                         # newest first
        if a:
            todo = todo[:int(a[0])]
    if not images_allowed():
        sys.exit("image host robots.txt disallows downloads - stopping")
    print(f"{len(todo)} listings need photos")
    for n, art_id in enumerate(todo, 1):
        got = download(art_id)
        if n % 10 == 0 or n == len(todo):
            print(f"[{n}/{len(todo)}] {art_id}: {got} photos")