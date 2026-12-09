import requests, re
from bs4 import BeautifulSoup
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0 Safari/537.36"}
r = requests.get("https://www.pfcclindia.com/newsDetails.php?ID=2425", headers=UA, timeout=40)
soup = BeautifulSoup(r.text, "html.parser")
for t in soup(["script", "style"]): t.decompose()
txt = " ".join(soup.get_text(" ").split())
i = txt.find("Request for Proposal")
print("LEN", len(txt)); print("TXT", txt[max(0, i-300): i+1500])
for el in soup.find_all(class_=True):
    if "Request for Proposal" in el.get_text() and len(el.get_text()) < 3000:
        print("CLASS", el.name, el.get("class"), el.get("id")); break
