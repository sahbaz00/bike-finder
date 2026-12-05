import re
import requests
from pathlib import Path
from urllib.robotparser import RobotFileParser

BASE = "https://bikemarkt.mtb-news.de"
HEADERS = {"User-Agent": "Mozilla/5.0 (university web-scraping course project)"}
OUT = Path("data/discovery")
OUT.mkdir(parents=True, exist_ok=True)

# 1) Does robots.txt allow us to fetch the start page?
rp = RobotFileParser(BASE + "/robots.txt")
rp.set_url(BASE + "/robots.txt")
rp.read()
print("robots allows start page:", rp.can_fetch(HEADERS["User-Agent"], BASE + "/"))
robots_txt = requests.get(BASE + "/robots.txt", headers=HEADERS, timeout=15).text
print("\n--- FULL robots.txt ---\n", robots_txt, "\n-----------------------")

# 2) Fetch the page and save it
r = requests.get(BASE + "/", headers=HEADERS, timeout=20)
html = r.text

(OUT / "bikemarkt.html").write_text(html, encoding="utf-8")
print("status", r.status_code, "length", len(html))

# 3) What do the links look like?
links = re.findall(r'href="([^"]+)"', html)
print("\n--- first links ---")
# print(links)
uniq = []
for l in links:
    if l not in uniq:
        uniq.append(l)
print("\nTotal unique links out of {}: {}".format(len(links), len(uniq)))
print("\n--- links that look like listings or categories ---")
shown = 0
for l in uniq:
    if re.search(r"/article|/bikemarkt|/anzeige|/listing|/kategorie|/category|/\d{4,}", l):
        print(" ", l)
        shown += 1
        if shown >= 40:
            break

# 4) Structured data?
print("\nJSON-LD blocks:", html.count("application/ld+json"))
print("__NEXT_DATA__:", "__NEXT_DATA__" in html)

# 5) Text around the first price
i = html.find("€")
print(i)
print("\n--- HTML around first '€' ---\n", html[max(0, i - 700): i + 300])