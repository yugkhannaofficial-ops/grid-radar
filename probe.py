import requests, re, collections
from bs4 import BeautifulSoup
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = requests.Session(); s.headers.update(UA)
B = "https://apps.powergrid.in/pgciltenders/u/"
soup = BeautifulSoup(s.get(B + "view-published-aoc.aspx", timeout=90).text, "lxml")
rows = soup.find_all("tr")[1:]
cats = collections.Counter(); cc = []
for tr in rows:
    t = tr.get_text(" | ", strip=True); m = re.search(r"Ref No: (\S+)", t)
    if not m: continue
    ref = m.group(1); p = ref.split("/")
    cats[(p[0][:2], p[1] if len(p) > 1 else "", p[2] if len(p) > 2 else "")] += 1
    if ref.startswith("CC/"): cc.append(tr)
print("## cats", cats.most_common(60))
for tr in cc[:25]: print("   CC:", tr.get_text(" | ", strip=True)[:200])
tr = cc[0]; links = {a.get_text(strip=True): a["href"] for a in tr.find_all("a", href=True)}
for k, h in links.items():
    r = s.get(B + h, timeout=60); sp = BeautifulSoup(r.text, "lxml")
    main = sp.find("div", id=re.compile("content|main", re.I)) or sp
    print("##", k, h); 
    for row in sp.find_all("tr"): print("     ", row.get_text(" | ", strip=True)[:250])
r = s.get(B + "view-published-tender-details.aspx?tid=f7890aea-0369-4572-b231-68e5b72b361b", timeout=60)
print("## tender details")
for row in BeautifulSoup(r.text, "lxml").find_all("tr"): print("     ", row.get_text(" | ", strip=True)[:250])
