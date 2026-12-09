import requests, json
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                  "Accept-Language": "en-US,en;q=0.9", "Accept": "*/*"})
r0 = S.get("https://www.nseindia.com/", timeout=30); print("home", r0.status_code, list(S.cookies.keys()))
r = S.get("https://www.nseindia.com/api/corporate-announcements?index=equities&symbol=TATAPOWER", timeout=30,
          headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
print("api", r.status_code, r.text[:200])
try:
    for row in r.json()[:6]:
        print({k: row.get(k) for k in ("desc", "attchmntFile", "attchmntText", "an_dt", "seq_id", "sort_date")})
except Exception as e: print("json err", e)
import feedparser
f = feedparser.parse(S.get("https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml", timeout=30).content)
for e in f.entries:
    if "Tata Power" in e.title: print("RSS", e.title, e.link, e.get("published"))
