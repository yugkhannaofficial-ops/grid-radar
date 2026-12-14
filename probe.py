import requests, re, io
from bs4 import BeautifulSoup
from pypdf import PdfReader
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = requests.Session(); s.headers.update(UA)
r = s.get("https://www.ctuil.in/bidding-calendar", timeout=60)
html = r.text
i = html.lower().find("bidding calendar", html.lower().find("<main") if "<main" in html.lower() else 0)
print("## calendar iframes", re.findall(r'<iframe[^>]+src="([^"]+)"', html)[:5])
print("## calendar urls", sorted(set(re.findall(r'(?:href|src|data-src)="([^"]*(?:calendar|bid|\.pdf|\.xlsx?)[^"]*)"', html, re.I)))[:30])
body = BeautifulSoup(html, "lxml")
for el in body.select("main, #content, .content, .page-content, article")[:3]:
    print("## block", el.name, el.get("class"), el.get_text(" | ", strip=True)[:1500])
for u in ["https://www.ctuil.in/uploads/ists_scheme_approve/179517356055CTU letter dated 20-11-2026 forwarding recommendations of 44th NCT meeting.pdf",
          "https://www.ctuil.in/uploads/assets/179689783545Status-of ISTS-TBCB_NR-Nov'26.pdf"]:
    b = s.get(u, timeout=90).content
    try:
        rd = PdfReader(io.BytesIO(b)); print("## PDF", u[-70:], len(rd.pages))
        for pg in rd.pages[:3]: print((pg.extract_text() or "")[:2500]); print("-----")
    except Exception as ex: print("## PDF ERR", u, ex, b[:200])
