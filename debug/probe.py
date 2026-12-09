import requests, re
from bs4 import BeautifulSoup
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0 Safari/537.36"}
r = requests.get("https://www.recpdcl.in/rectpcltender", headers=UA, timeout=40)
soup = BeautifulSoup(r.text, "html.parser")
a = soup.find("a", href=re.compile("RFP_Jaisalmer"))
if a:
    p = a
    for lvl in range(6):
        p = p.parent
        print("=== parent level", lvl, p.name, p.get("class"), len(str(p)))
        if len(str(p)) < 3000:
            print(str(p)[:3000])
for u in ["https://powermin.gov.in/en/content/tenders-tbcb-transmission-projects", "https://cea.nic.in/comm-trans/national-committee-on-transmission/?lang=en", "https://www.pfcclindia.com/"]:
    try:
        x = requests.get(u, headers=UA, timeout=40)
        print("###", u, x.status_code, x.url, len(x.text))
        s = BeautifulSoup(x.text, "html.parser")
        for l in s.find_all("a", href=True)[:400]:
            t = " ".join(l.get_text(" ").split())
            if re.search(r"tbcb|rfp|tender|transmission|nct|minutes", t + l["href"], re.I):
                print("   ", t[:90], "->", l["href"][:120])
    except Exception as e:
        print("###", u, e)
r = requests.get("https://api.bseindia.com/BseIndiaAPI/api/AnnGetData/w?strCat=-1&strPrevDate=20261208&strScrip=&strSearch=P&strToDate=20261209&strType=C",
                 headers={**UA, "Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com"}, timeout=30)
print("BSE AnnGetData", r.status_code, r.text[:300])
