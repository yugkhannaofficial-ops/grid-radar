import requests, re
from bs4 import BeautifulSoup
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = requests.Session(); s.headers.update(UA)
seen = set()
for u in ["https://www.ctuil.in/", "https://ctuil.in/", "https://www.ctuil.in/nct", "https://www.ctuil.in/isp", "https://www.ctuil.in/tbcb"]:
    try:
        r = s.get(u, timeout=40); soup = BeautifulSoup(r.text, "lxml")
        print("##", u, r.status_code, len(r.text))
        for a in soup.find_all("a", href=True):
            t = a.get_text(" ", strip=True); h = requests.compat.urljoin(r.url, a["href"])
            if h in seen: continue
            seen.add(h)
            if re.search(r"bid|tbcb|nct|scheme|calendar|award|transmission plan|isp|rtm|status|approved", t + " " + h, re.I):
                print("   ", t[:70], "->", h[:150])
    except Exception as ex:
        print("##", u, "ERR", ex)
