import requests, re
from bs4 import BeautifulSoup
import feedparser
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
for u in ["https://powerline.net.in/news", "https://powerline.net.in/feed/", "https://powerline.net.in/news/feed/", "https://powerline.net.in/category/news/feed/"]:
    try:
        r = requests.get(u, headers=UA, timeout=40); print("##", u, r.status_code, len(r.text), r.headers.get("content-type"))
        if "xml" in (r.headers.get("content-type") or "") or r.text.lstrip().startswith("<?xml"):
            f = feedparser.parse(r.content); print("   entries", len(f.entries))
            for e in f.entries[:5]: print("   ", e.get("published"), "|", e.get("title"), "|", e.get("link"), "|", (e.get("summary") or "")[:120])
        else:
            soup = BeautifulSoup(r.text, "lxml")
            print("   feeds:", [l.get("href") for l in soup.find_all("link", type=re.compile("rss|atom"))])
            for a in soup.find_all("a", href=True)[:400]:
                t = a.get_text(" ", strip=True)
                if len(t) > 40: print("    a:", t[:100], "->", a["href"][:120])
    except Exception as ex: print("##", u, "ERR", ex)
