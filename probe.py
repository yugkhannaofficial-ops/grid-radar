import requests, re
from bs4 import BeautifulSoup
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
for base in ["https://mahatenders.gov.in", "https://mptenders.gov.in", "https://etender.up.nic.in", "https://wbtenders.gov.in"]:
    s = requests.Session(); s.headers.update(UA)
    try:
        r0 = s.get(base + "/nicgep/app", timeout=40)
        print("##", base, "home", r0.status_code, len(r0.text), r0.url)
        print("   ", BeautifulSoup(r0.text, "lxml").get_text(" ", strip=True)[:300])
        links = [(a.get_text(" ", strip=True), a["href"]) for a in BeautifulSoup(r0.text, "lxml").find_all("a", href=True)]
        for t, h in links:
            if re.search(r"organisation|latest|active", t + h, re.I): print("    link:", t[:50], h[:150])
        r = s.get(base + "/nicgep/app?page=FrontEndTendersByOrganisation&service=page", timeout=40)
        soup = BeautifulSoup(r.text, "lxml")
        print("   org page", r.status_code, len(r.text), soup.get_text(" ", strip=True)[:200])
        for a in soup.find_all("a", href=True):
            t = a.get_text(" ", strip=True); tr = a.find_parent("tr")
            row = tr.get_text(" | ", strip=True) if tr else t
            if re.search(r"transmission|transco|PTCL|vidyut|electric", row, re.I): print("    org:", row[:120], "->", a["href"][:160])
    except Exception as ex:
        print("##", base, "ERR", type(ex).__name__, str(ex)[:150])
s = requests.Session(); s.headers.update(UA)
r = s.get("https://apps.powergrid.in/pgciltenders/u/default.aspx", timeout=40)
soup = BeautifulSoup(r.text, "lxml")
print("## PG links")
for a in soup.find_all("a", href=True): print("   ", a.get_text(" ", strip=True)[:60], "->", a["href"][:150])
for f in soup.find_all("input"): print("   input", f.get("type"), f.get("name"), (f.get("value") or "")[:40])
for tr in soup.find_all("tr")[:15]: print("   tr:", tr.get_text(" | ", strip=True)[:200])
r = s.get("https://www.wbsetcl.in/", timeout=40)
for a in BeautifulSoup(r.text, "lxml").find_all("a", href=True):
    if re.search(r"tender|nit", a.get_text(" ", strip=True) + a["href"], re.I): print("## WB", a.get_text(" ", strip=True)[:60], a["href"][:150])
