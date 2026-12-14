import requests, re, sys
from bs4 import BeautifulSoup
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
GEP = ["https://mahatenders.gov.in", "https://eproc.rajasthan.gov.in", "https://mptenders.gov.in", "https://etender.up.nic.in",
       "https://tntenders.gov.in", "https://tendersodisha.gov.in", "https://wbtenders.gov.in", "https://etenders.hry.nic.in",
       "https://eproc.punjab.gov.in", "https://eprocure.gov.in/eprocure", "https://pstcl.etender.gov.in", "https://hptenders.gov.in",
       "https://jktenders.gov.in", "https://etenders.kerala.gov.in", "https://uktenders.gov.in", "https://etenders.chd.nic.in"]
for base in GEP:
    url = base + "/nicgep/app?page=FrontEndTendersByOrganisation&service=page"
    if "eprocure.gov.in" in base: url = base + "/app?page=FrontEndTendersByOrganisation&service=page"
    try:
        s = requests.Session(); s.headers.update(S.headers)
        r = s.get(url, timeout=40)
        soup = BeautifulSoup(r.text, "lxml")
        rows = []
        for a in soup.find_all("a", href=True):
            t = a.get_text(" ", strip=True)
            if re.search(r"transmission|transco|electricity|power|vidyut|urja|energy|PTCL|TRANSCO", t, re.I) and "DirectLink" in a["href"]:
                tr = a.find_parent("tr"); rows.append((tr.get_text(" | ", strip=True)[:140] if tr else t, a["href"]))
        print("##", base, r.status_code, len(r.text), "orgs:", len(rows))
        for t, h in rows[:12]: print("   ", t)
        tx = next((h for t, h in rows if re.search(r"transmission|transco|PTCL", t, re.I)), None)
        if tx:
            link = tx if tx.startswith("http") else base.rsplit("/nicgep",1)[0] + ("/nicgep" if "nicgep" in url else "/eprocure") + "/" + tx.lstrip("/").split("nicgep/")[-1].split("eprocure/")[-1]
            r2 = s.get(link, timeout=40)
            soup2 = BeautifulSoup(r2.text, "lxml")
            tab = soup2.find("table", id="table") or soup2
            trs = tab.find_all("tr")
            print("   -> list", r2.status_code, link[:120], "rows", len(trs))
            for tr in trs[1:6]: print("      ", tr.get_text(" | ", strip=True)[:260])
    except Exception as ex:
        print("##", base, "ERR", type(ex).__name__, str(ex)[:150])
OTHER = ["https://apps.powergrid.in/pgciltenders/u/default.aspx", "https://www.powergrid.in/en/tenders", "https://www.getcogujarat.com/tenders",
         "https://www.getcogujarat.com/", "https://kptcl.karnataka.gov.in/", "https://www.tantransco.tn.gov.in/", "https://aptransco.gov.in/",
         "https://tgtransco.cgg.gov.in/", "https://energy.rajasthan.gov.in/rvpnl", "https://www.mahatransco.in/tenders", "https://www.mptransco.in/tender",
         "https://www.upptcl.org/", "https://www.optcl.co.in/tenders", "https://www.wbsetcl.in/", "https://www.hvpn.org.in/", "https://www.ksebl.in/tenders",
         "https://www.nprocure.com/", "https://tender.nprocure.com/", "https://etender.cpwd.gov.in/", "https://gem.gov.in/", "https://www.tsprocurement.com/"]
for u in OTHER:
    try:
        r = S.get(u, timeout=30); t = BeautifulSoup(r.text, "lxml").get_text(" ", strip=True)
        print("##", u, r.status_code, len(r.text), "|", t[:200])
    except Exception as ex:
        print("##", u, "ERR", type(ex).__name__, str(ex)[:120])
