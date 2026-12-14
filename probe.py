import requests, re, io
from bs4 import BeautifulSoup
from pypdf import PdfReader
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = requests.Session(); s.headers.update(UA)
r = s.get("https://www.ctuil.in/ists-schemes", timeout=60); soup = BeautifulSoup(r.text, "lxml")
rows = []
for tr in soup.find_all("tr"):
    tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]; a = tr.find("a", href=True)
    if len(tds) >= 3 and a and "NCT" in tds[2] or (len(tds) >= 3 and a and "MoP" in tds[2]): rows.append((tds[1], tds[2], requests.compat.urljoin(r.url, a["href"])))
print("## rows", len(rows))
for d, t, u in rows[:7]:
    b = s.get(u, timeout=90).content
    txt = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(b)).pages[:8])
    flat = re.sub(r"\s+", " ", txt)
    print("##", d, t[:80], "chars", len(flat))
    i = flat.find("Estimated")
    print("   >>", flat[max(0, i-400): i+2200])
