import re
import time
import requests
from pathlib import Path
from urllib.robotparser import RobotFileParser

BASE = "https://bikemarkt.mtb-news.de"
H = {"User-Agent": "Mozilla/5.0 (university web-scraping course project)"}
OUT = Path("data/discovery")
OUT.mkdir(parents=True, exist_ok=True)

# robots check using the text we downloaded ourselves
robots = requests.get(BASE + "/robots.txt", headers=H, timeout=15).text
rp = RobotFileParser()
rp.parse(robots.splitlines())
for p in ["/", "/category/1-mountainbikes", "", "/article/1749202-test"]:
    print("allowed:", p, rp.can_fetch("*", BASE + p))

# 1) category page
time.sleep(2)
r = requests.get(BASE + "/category/1-mountainbikes", headers=H, timeout=20)
html = r.text
(OUT / "category.html").write_text(html, encoding="utf-8")
arts = list(dict.fromkeys(re.findall(r'href="(/article/[^"?#]+)', html)))
print("\ncategory status:", r.status_code, "| article links:", len(arts))
print("first 5:", arts[:5])
pages = sorted(set(re.findall(r'href="([^"]*[?&]page=\d+[^"]*)"', html)))
print("pagination links:", pages[:8])

# 2) one listing page
time.sleep(2)
r = requests.get(BASE + arts[0], headers=H, timeout=20)
a = r.text
(OUT / "article.html").write_text(a, encoding="utf-8")
print("\narticle:", arts[0], "| status:", r.status_code, "| length:", len(a))
print("\n--- JSON-LD ---")
for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', a, re.S):
    print(m[:1800])
    print("...")
print("\n<time> tags:", re.findall(r"<time[^>]*>", a)[:5])
print("image urls on page:", len(set(re.findall(r"https://[^\"' ]*bikemarkt-images[^\"' ]+", a))))

# 3) sitemap
time.sleep(2)
s = requests.get(BASE + "/sitemap/bikemarkt-index.xml", headers=H, timeout=20).text
print("\n--- sitemap index (first 800 chars) ---\n", s[:800])