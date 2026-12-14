import requests, re
from bs4 import BeautifulSoup
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = requests.Session(); s.headers.update(UA)
B = "https://apps.powergrid.in/pgciltenders/u/"
for page in ["view-published-tender.aspx?dt=sevendays", "view-published-aoc.aspx", "view-published-corrigendum.aspx?dt=sevendays"]:
    r = s.get(B + page, timeout=60); soup = BeautifulSoup(r.text, "lxml")
    print("##", page, r.status_code, len(r.text))
    trs = soup.find_all("tr"); print("   rows", len(trs))
    for tr in trs[:12]:
        print("   tr:", tr.get_text(" | ", strip=True)[:300])
        for a in tr.find_all("a", href=True)[:3]: print("      a:", a.get_text(" ", strip=True)[:40], a["href"][:160])
    print("   pager:", [a.get_text(strip=True) for a in soup.find_all("a", href=re.compile("Page\\$"))][:10])
r = s.get(B + "view-published-tender-details.aspx?tid=2282d26c-2446-4638-a6d7-5bc6839f7b42", timeout=60)
print("## details", r.status_code, BeautifulSoup(r.text, "lxml").get_text(" | ", strip=True)[:1500])
for base in ["https://mahatenders.gov.in", "https://mptenders.gov.in"]:
    s2 = requests.Session(); s2.headers.update(UA)
    r0 = s2.get(base + "/nicgep/app", timeout=40); soup = BeautifulSoup(r0.text, "lxml")
    for a in soup.find_all("a", href=True):
        if re.search(r"Organisation|Latest|Active|Closing|Status|Results", a["href"] + a.get_text(), re.I):
            print("##", base, a.get_text(" ", strip=True)[:40], a["href"][:200])
    org = next((a["href"] for a in soup.find_all("a", href=True) if "FrontEndTendersByOrganisation" in a["href"]), None)
    if org:
        r1 = s2.get(requests.compat.urljoin(r0.url, org), timeout=40); sp = BeautifulSoup(r1.text, "lxml")
        print("   org page", r1.status_code, len(r1.text))
        for tr in sp.find_all("tr"):
            t = tr.get_text(" | ", strip=True)
            if re.search(r"transmission|transco|electric|vidyut|power", t, re.I):
                a = tr.find("a", href=True); print("    ", t[:120], "->", a["href"][:200] if a else "")
r = s.get("https://www.wbsetcl.in/tender.php", timeout=40); soup = BeautifulSoup(r.text, "lxml")
print("## WB", r.status_code, len(r.text))
for tr in soup.find_all("tr")[:10]: print("   ", tr.get_text(" | ", strip=True)[:250], [a["href"][:100] for a in tr.find_all("a", href=True)][:2])
