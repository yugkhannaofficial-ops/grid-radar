import requests, re, io
from bs4 import BeautifulSoup
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = requests.Session(); s.headers.update(UA)
for u in ["https://www.ctuil.in/bidding-calendar", "https://www.ctuil.in/rtmtbcb", "https://www.ctuil.in/ists-schemes"]:
    r = s.get(u, timeout=60); soup = BeautifulSoup(r.text, "lxml")
    print("##", u, r.status_code, len(r.text))
    main = soup.find("main") or soup.find(id="content") or soup
    for tr in main.find_all("tr")[:25]: print("   tr:", tr.get_text(" | ", strip=True)[:260], [a["href"][-80:] for a in tr.find_all("a", href=True)][:2])
    for a in main.find_all("a", href=True):
        h = a["href"]
        if re.search(r"\.(pdf|xlsx?)$", h, re.I): print("   doc:", a.get_text(" ", strip=True)[:80], "->", h[:160])
pdf = None
r = s.get("https://www.ctuil.in/bidding-calendar", timeout=60)
for a in BeautifulSoup(r.text, "lxml").find_all("a", href=True):
    if a["href"].lower().endswith(".pdf"): pdf = requests.compat.urljoin(r.url, a["href"]); break
if pdf:
    from pypdf import PdfReader
    b = s.get(pdf, timeout=60).content
    rd = PdfReader(io.BytesIO(b)); print("## PDF", pdf, len(rd.pages))
    print(rd.pages[0].extract_text()[:3000])
