"""Grid Radar: fetch every source, tag items with rules, keep a permanent archive, and write the website's data.

Run:  python scripts/radar.py            (normal hourly run)
      python scripts/radar.py --offline  (rebuild site data from the archive only)
"""
import collections
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import traceback
from email.utils import format_datetime
from urllib.parse import quote, urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
import rules  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVE_DIR = os.path.join(ROOT, "data", "archive")
STATE_PATH = os.path.join(ROOT, "data", "state.json")
SITE_DATA = os.path.join(ROOT, "site", "data")
SITE_DAYS = 180
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9"})


def log(*a):
    print(*a, flush=True)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, obj, compact=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def iso(d):
    return d.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z") if d else None


def parse_iso(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def clean(text):
    text = html.unescape(BeautifulSoup(text or "", "html.parser").get_text(" "))
    return re.sub(r"\s+", " ", text).strip()


OCR_BUDGET = [8]  # scanned PDFs read per run (each takes a few seconds)


def ocr_pdf(data, pages=3):
    """Free OCR for scanned PDFs: poppler's pdftoppm + tesseract, when installed (the scheduled workflow installs them)."""
    import shutil
    import subprocess
    import tempfile
    if OCR_BUDGET[0] <= 0 or not shutil.which("tesseract") or not shutil.which("pdftoppm"):
        return ""
    OCR_BUDGET[0] -= 1
    with tempfile.TemporaryDirectory() as d:
        pdf = os.path.join(d, "doc.pdf")
        with open(pdf, "wb") as f:
            f.write(data)
        try:
            subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", "-l", str(pages), pdf, os.path.join(d, "p")],
                           check=True, timeout=120, capture_output=True)
            out = []
            for img in sorted(x for x in os.listdir(d) if x.endswith(".png")):
                r = subprocess.run(["tesseract", os.path.join(d, img), "-", "-l", "eng", "--psm", "4"],
                                   timeout=120, capture_output=True, text=True)
                out.append(r.stdout)
            return "\n".join(out)
        except Exception as ex:
            log("   ocr failed:", type(ex).__name__, str(ex)[:100])
            return ""


def item_id(url, title):
    return hashlib.sha1((url or title).encode("utf-8")).hexdigest()[:14]


# Dates written inside links/file names, e.g. 07122026, 07.12.2026, 07-12-2026
DATE_PATTERNS = [
    (re.compile(r"(?<!\d)(\d{2})[.\-/_](\d{2})[.\-/_](20\d{2})(?!\d)"), "dmy"),
    (re.compile(r"(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)"), "dmy"),
    (re.compile(r"(?<!\d)(20\d{2})[.\-/_](\d{2})[.\-/_](\d{2})(?!\d)"), "ymd"),
    (re.compile(r"/(20\d{2})/(\d{2})/"), "ym"),
]


def date_in(text):
    for rx_, kind in DATE_PATTERNS:
        for m in rx_.finditer(text):
            try:
                if kind == "dmy":
                    d = dt.datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), 12, tzinfo=IST)
                elif kind == "ymd":
                    d = dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12, tzinfo=IST)
                else:
                    d = dt.datetime(int(m.group(1)), int(m.group(2)), 1, 12, tzinfo=IST)
            except ValueError:
                continue
            if dt.datetime(2010, 1, 1, tzinfo=IST) <= d <= NOW + dt.timedelta(days=2):
                return d
    return None


# ---------------------------------------------------------------- fetchers
_last_gnews = [0.0]
_gnews_blocked = [0]


def fetch_feed(url, timeout=30):
    gnews = "news.google.com" in url
    if gnews and _gnews_blocked[0] >= 2:
        raise RuntimeError("Google News is refusing requests this hour; skipped (will retry next hour)")
    for attempt in range(3):
        if gnews:  # be gentle with Google News: at most one request every 4 seconds
            wait = 4 - (time.time() - _last_gnews[0])
            if wait > 0:
                time.sleep(wait)
            _last_gnews[0] = time.time()
        r = S.get(url, timeout=timeout)
        if r.status_code in (429, 503) and gnews and attempt == 2:
            _gnews_blocked[0] += 1
        if r.status_code in (429, 503) and attempt < 2:
            log("   429 from", urlparse(url).netloc, "- waiting", 30 * (attempt + 1), "s")
            time.sleep(30 * (attempt + 1))
            continue
        break
    r.raise_for_status()
    return feedparser.parse(r.content)


def entry_date(e):
    for k in ("published_parsed", "updated_parsed"):
        if e.get(k):
            return dt.datetime(*e[k][:6], tzinfo=dt.timezone.utc)
    return None


def gnews_url(query):
    return ("https://news.google.com/rss/search?q=" + quote(query + " when:14d") + "&hl=en-IN&gl=IN&ceid=IN:en")


def fetch_gnews(src, query=None):
    feed = fetch_feed(gnews_url(query or src["query"]))
    out = []
    for e in feed.entries:
        title = clean(e.get("title"))
        publisher = (e.get("source") or {}).get("title") or ""
        if publisher and title.endswith(" - " + publisher):
            title = title[: -len(" - " + publisher)]
        out.append({"title": title, "url": e.get("link"), "published": entry_date(e),
                    "summary": "", "publisher": publisher or "Google News"})
    return out


def fetch_gnews_companies(src, companies):
    picks = [c for c in companies if c["segment"] in ("owner", "epc", "transformer", "conductor", "tower")]
    out = []
    for i in range(0, len(picks), 5):
        batch = picks[i:i + 5]
        names = " OR ".join('"%s"' % c["aliases"][0] for c in batch)
        q = "(%s) (order OR contract OR transmission OR substation OR transformer OR tender)" % names
        try:
            out += fetch_gnews(src, q)
        except Exception as ex:  # one bad batch should not stop the rest
            log("   batch failed:", names, ex)
    for it in out:
        it["require_company"] = True
    return out


def fetch_rss(src):
    feed = fetch_feed(src["url"])
    out = []
    for e in feed.entries:
        out.append({"title": clean(e.get("title")), "url": e.get("link"), "published": entry_date(e),
                    "summary": clean(e.get("summary"))[:400], "publisher": src["name"]})
    return out


SKIP_DOC_RE = re.compile(r"\b(hindi|appendix|annexure|agreement|format|NIT notification|undertaking|affidavit|checklist|"
                         r"declaration|power of attorney|bank guarantee|draft)\b|^(click here|download|view|more|read more|"
                         r"home|back|top|login|sitemap|faq|contact us?)$", re.I)


PUBLISHED_RE = re.compile(r"(published|posted|uploaded|issued|dated|date of (issue|publication))\s*(on|:)?\s*"
                          r"\d{1,2}[.\-/ ]\d{1,2}[.\-/ ]20\d{2}", re.I)


YMD_RE = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")


def earliest_ymd(text):
    best = None
    for m in YMD_RE.finditer(text):
        try:
            d = dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12, tzinfo=IST)
        except ValueError:
            continue
        if d <= NOW + dt.timedelta(days=1) and (best is None or d < best):
            best = d
    return best


def page_description(url, after=None, before=None):
    """Free description of a notice page: its meta description, else the first paragraph of its main text."""
    try:
        r = S.get(url, timeout=25)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
    except Exception as ex:
        log("   detail page failed:", url, ex)
        return ""
    for sel in ({"property": "og:description"}, {"name": "description"}):
        m = soup.find("meta", attrs=sel)
        if m and len(clean(m.get("content", ""))) > 40:
            return clean(m["content"])
    for tag in soup(["script", "style", "nav", "header", "footer"]):
        tag.decompose()
    if after:
        text = clean(soup.get_text(" "))
        if after in text:
            text = text.split(after, 1)[1]
        if before and before in text:
            text = text.split(before, 1)[0]
        return re.sub(r"\s*\(pdf file\)", ";", text).strip(" ;")[:600]
    main = soup.find(["main", "article"]) or soup.find(class_=re.compile("content|detail|news", re.I)) or soup.body
    text = clean(main.get_text(" ")) if main else ""
    return text[:600]


NAV_RE = re.compile(r"About Us.{0,80}(Mission|Vision|Board of Directors)|Board Of Directors.{0,60}(Core Business|CSR|Financials)|"
                    r"Core Business Functions|^(TBCB|Tenders?|Home)( · .*)?$|Know More$", re.I)


def tidy_heading(h):
    """Shorten boilerplate like 'Request for Proposal ... for the project i.e., "X" through TBCB' to the project name."""
    m = re.search(r"[“\"]([^”\"]{8,200})[”\"]", h)
    if m:
        kind = "Intra-state" if re.search(r"intra-?state", h, re.I) else ("Inter-state" if re.search(r"inter-?state", h, re.I) else "")
        return (m.group(1).strip() + (" (" + kind + " TBCB)" if kind else ""))
    h = re.sub(r"^request for proposal (document )?for (the )?selection of bidders? (as|for) (the )?(transmission (of )?service provider )?"
               r"(on build,? own,? operate and (transfer|maintain) \((BOOT|BOOM)\) basis )?(for |to establish )?(the )?(project )?(i\.e\.,? )?",
               "", h, flags=re.I)
    return h[:1].upper() + h[1:] if h else h


def fetch_page(src, state):
    """Record links on a page the first time they appear. First visit only keeps links dated in the last 90 days."""
    r = S.get(src["url"], timeout=40)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    flt = re.compile(src.get("link_filter", "."), re.I)
    seen = state.setdefault("page_links", {}).setdefault(src["id"], {})
    first_visit = not seen
    out = []
    seeded = 0
    anchors = soup.find_all("a", href=True)
    log("   page %s: %d bytes, %d links" % (src["id"], len(r.text), len(anchors)))
    for a in anchors:
        href = urljoin(r.url, a["href"].strip())
        if not href.startswith("http") or href in seen:
            continue
        text = clean(a.get_text(" ")) or clean(a.get("title", ""))
        if SKIP_DOC_RE.search(text):
            seen[href] = iso(NOW)
            continue
        context = text
        if len(text) < 40:  # short labels like "RFP": add the row's title (bold text or first words of the row)
            row = a.find_parent("tr") or a.find_parent("li") or a.find_parent(["p", "div"])
            heading = ""
            if row is not None:
                h = row.find(["b", "strong", "h3", "h4", "h5", "h6"])
                heading = clean(h.get_text(" ")) if h is not None else ""
                if not heading or heading.lower() == text.lower():
                    heading = clean(row.get_text(" "))[:180]
            heading = tidy_heading(heading)
            if heading and text.lower() not in heading.lower():
                context = heading + " · " + text
            elif heading:
                context = heading
        raw_context = context
        context = tidy_heading(context)
        if NAV_RE.search(context):
            continue
        if not flt.search(href + " " + context) or len(context) < 6:
            continue
        seen[href] = iso(NOW)
        d = date_in(href + " " + context)
        if first_visit and (d is None or d < NOW - dt.timedelta(days=90)):
            if seeded < src.get("seed", 0):
                seeded += 1
            else:
                continue
        summary = raw_context if raw_context.strip(" ·") != context.strip(" ·") else ""
        if src.get("detail_pages") and not href.lower().endswith(".pdf"):
            summary = page_description(href, src.get("content_after"), src.get("content_before")) or summary
        dated_by = "link" if d else "first-seen"
        if not d and summary:
            m = PUBLISHED_RE.search(summary)
            d = date_in(m.group(0)) if m else earliest_ymd(summary)
            dated_by = "notice" if d else dated_by
        out.append({"title": context[:300], "url": href, "published": d, "summary": summary[:600],
                    "publisher": src["name"], "dated_by": dated_by, "detail_checked": bool(src.get("detail_pages"))})
    return out


def fetch_bse(src, state):
    """BSE corporate announcements for yesterday and today. Pages until it meets announcements already seen."""
    seen = set(state.setdefault("bse_seen", []))
    today = NOW.astimezone(IST)
    prev = (today - dt.timedelta(days=1)).strftime("%Y%m%d")
    to = today.strftime("%Y%m%d")
    hdr = {"Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com", "Accept": "application/json"}
    out, new_ids = [], []
    for page in range(1, 120):
        url = ("https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w?pageno=%d&strCat=-1&strPrevDate=%s"
               "&strScrip=&strSearch=P&strToDate=%s&strType=C&subcategory=-1" % (page, prev, to))
        r = S.get(url, headers=hdr, timeout=30)
        r.raise_for_status()
        try:
            rows = (r.json() or {}).get("Table") or []
        except ValueError:
            raise RuntimeError("BSE did not return JSON (%s): %s" % (r.status_code, r.text[:150]))
        if not rows:
            if page == 1:
                log("   bse page 1 empty:", r.status_code, r.text[:200])
            break
        fresh = 0
        for row in rows:
            nid = str(row.get("NEWSID"))
            if nid in seen:
                continue
            fresh += 1
            new_ids.append(nid)
            att = row.get("ATTACHMENTNAME")
            link = ("https://www.bseindia.com/xml-data/corpfiling/AttachLive/" + att) if att else \
                   ("https://www.bseindia.com/stock-share-price/x/x/%s/corp-announcements/" % row.get("SCRIP_CD"))
            d = parse_iso(row.get("NEWS_DT") or row.get("DissemDT"))
            if d and d.tzinfo is None:
                d = d.replace(tzinfo=IST)
            subject = clean(row.get("NEWSSUB") or "")
            headline = clean(row.get("HEADLINE") or "")
            out.append({"title": subject or headline, "url": link, "published": d,
                        "summary": headline[:400] if headline != subject else "",
                        "publisher": "BSE", "company_text": row.get("SLONGNAME") or "",
                        "category": " / ".join(x for x in (row.get("CATEGORYNAME"), row.get("SUBCATNAME")) if x)})
        if fresh == 0:
            break
        time.sleep(0.4)
    state["bse_seen"] = (new_ids + list(state.get("bse_seen", [])))[:8000]
    return out


def fetch_nse_rss(src):
    r = S.get(src["url"], timeout=30, headers={"Referer": "https://www.nseindia.com/"})
    r.raise_for_status()
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries:
        title = clean(e.get("title"))
        desc = clean(e.get("description") or e.get("summary"))
        desc = re.sub(r"^.*?has informed the Exchange (about|regarding|that)\s*", "", desc, flags=re.I)
        desc = re.sub(r"\s*\|?SUBJECT:.*$", "", desc, flags=re.I) or desc
        pub = entry_date(e)
        if pub is None:
            try:
                pub = dt.datetime.strptime(e.get("published", ""), "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
            except ValueError:
                pub = None
        out.append({"title": title + (" – " + desc[:200] if desc and desc.lower() not in title.lower() else ""),
                    "url": e.get("link"), "published": pub, "summary": desc[:400],
                    "publisher": "NSE", "company_text": title})
    return out


def fetch_nse_api(src, companies):
    """Every announcement of each tracked NSE-listed company (the exchange-wide RSS only carries a slice of them)."""
    out, fails = [], 0
    cutoff = NOW - dt.timedelta(days=src.get("days", 7))
    for c in companies:
        sym = c.get("nse")
        if not sym or fails >= 4:
            continue
        try:
            r = S.get("https://www.nseindia.com/api/corporate-announcements?index=equities&symbol=" + quote(sym), timeout=30,
                      headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
            r.raise_for_status()
            rows = r.json()
            fails = 0
        except Exception as ex:
            fails += 1
            log("   nse api failed:", sym, str(ex)[:120])
            time.sleep(2)
            continue
        for row in rows[:40]:
            try:
                pub = dt.datetime.strptime(row.get("an_dt", ""), "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
            except ValueError:
                continue
            if pub < cutoff:
                continue
            name, desc = clean(row.get("sm_name") or c["name"]), clean(row.get("desc"))
            text = clean(row.get("attchmntText"))
            text = re.sub(r"^.*?has informed the Exchange (about|regarding|that)\s*", "", text, flags=re.I)
            url = row.get("attchmntFile") or ("https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol="
                                              + quote(sym))
            out.append({"title": name + " – " + (desc or "Announcement") +
                        (" – " + text[:160] if text and desc and len(text) < 220 and text.lower() not in desc.lower() else ""),
                        "url": url, "published": pub, "summary": text[:400], "publisher": "NSE",
                        "company_text": name, "category": desc})
        time.sleep(1.0)
    return out


def nse_key(it_or_raw):
    """Same filing seen via RSS and via the per-company API: same company and same minute."""
    pub = it_or_raw.get("published")
    pub = pub.isoformat() if isinstance(pub, dt.datetime) else (pub or "")
    name = it_or_raw.get("company_text") or it_or_raw.get("title", "").split(" – ")[0]
    return re.sub(r"[^a-z]", "", name.lower())[:30] + "|" + pub[:16]



# ---------------------------------------------------------------- POWERGRID tender portal
PG = "https://apps.powergrid.in/pgciltenders/u/"
PG_MAJOR = re.compile(r"\b(765|400|220|500|800|1150)\s?kV\b|HVDC|transformer|reactor|STATCOM|BESS|battery energy|\bGIS\b|"
                      r"sub-?station package|line package|TL package|\bpackage\b|conductor|re-?conductoring|tower package|"
                      r"turnkey|transmission scheme|transmission system", re.I)
PG_MINOR = re.compile(r"repair|painting|repainting|maintenance|\bAMC\b|hiring|vehicle|housekeeping|horticulture|drone|computer|"
                      r"nuts|bolts|washers|civil work|survey|security|canteen|stationery|printing|furniture|air ?condition|"
                      r"insurance|manpower|cleaning|testing kit|test kit|relay test|consultancy|training|replacement|rewinding|"
                      r"foundation|road|boundary wall|pathway|renovation|levell?ing|gravel|control room building|quarters", re.I)
PG_DT = re.compile(r"\d{1,2}-[A-Za-z]{3}-\d{4}(?: \d{1,2}:\d{2} [AP]M)?")


def pg_date(text):
    m = PG_DT.search(text or "")
    if not m:
        return None
    for f in ("%d-%b-%Y %I:%M %p", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(m.group(0), f).replace(tzinfo=IST)
        except ValueError:
            pass
    return None


def pg_major(ref, title):
    cat = (ref.split("/") + ["", "", ""])[2]
    if PG_MINOR.search(title) or cat.startswith(("S-", "G-MISC", "G-IT", "G-HF", "W-CIVIL")):
        return False
    return ref.startswith("CC/") or bool(PG_MAJOR.search(title))


def fetch_powergrid_tenders(src):
    """New tenders from POWERGRID's own tender site (last 7 days), keeping the big transmission packages."""
    soup = BeautifulSoup(S.get(PG + "view-published-tender.aspx?dt=sevendays", timeout=60).text, "lxml")
    out = []
    for tr in soup.find_all("tr")[1:]:
        tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        a = tr.find("a", href=re.compile("tender-details"))
        if len(tds) < 6 or not a:
            continue
        loc = tds[1]
        ref, _, title = tds[2].partition(" / ")
        ref, title = ref.strip(), (title.strip() or tds[3].strip(" /"))
        cells = [t for t in tds[3:] if PG_DT.search(t)]  # due / opening, then published
        due, published = (pg_date(cells[0]) if cells else None), (pg_date(cells[-1]) if cells else None)
        if re.fullmatch(r"[A-Z]{2}-BESS-\d+", title):
            title = "Battery energy storage (BESS) package " + title
        if not pg_major(ref, title):
            continue
        summary = "POWERGRID tender %s. Location: %s." % (ref, loc) + (" Bids due %s." % due.strftime("%d %b %Y") if due else "")
        out.append({"title": "POWERGRID tender: " + title, "url": PG + a["href"], "published": published,
                    "summary": summary, "publisher": "POWERGRID", "category": "Tender", "deadline": iso(due) if due else None})
    return out


WB_BIG = re.compile(r"(construction|erection|establishment|supply|design).{0,120}(sub-?station|transmission line|\bline\b|"
                    r"transformer|reactor|GIS)|transformer.{0,40}(supply|procurement)|\b\d{2,3}\s?MVA\b", re.I)
WB_SMALL = re.compile(r"tube ?well|residential|quarters|water|tank|trench|earth (mat|pit|rod)|earthing|cycle stand|air.?condition|"
                      r"clamps?|connectors?|hardware|ACDB|ACDB|DCDB|\b33\s?KV\b.{0,30}(bay|feeder|structure)|\bstructures?\b|"
                      r"fencing|lighting|painting|repair|maintenance|shifting", re.I)


def wb_keep(title):
    return bool(WB_BIG.search(title)) and not WB_SMALL.search(title) and not PG_MINOR.search(title) \
        and bool(re.search(r"\b(132|220|400|765)\s?kV", title, re.I))


def fetch_wbsetcl(src):
    """West Bengal transmission utility's tender page (one of the few state utility sites that answers GitHub's servers).
    Only big jobs: new lines, substations, transformers at 132 kV and above."""
    base = "https://www.wbsetcl.in/"
    soup = BeautifulSoup(S.get(base + "tender.php", timeout=60).text, "lxml")
    out = []
    for tr in soup.find_all("tr"):
        text = tr.get_text(" ", strip=True)
        m = re.search(r"Details:\s*(.+?)(?:\s*Click here|\s*Starting Date|$)", text)
        pdf = next((a["href"] for a in tr.find_all("a", href=True) if a["href"].lower().endswith(".pdf")), None)
        if not m or not pdf:
            continue
        title = m.group(1).strip()
        if not wb_keep(title):
            continue
        nit = text.split("Dated")[0].strip(" :-")[:120]
        when_ = date_in(text)
        out.append({"title": "WBSETCL tender: " + title, "url": requests.compat.urljoin(base, pdf), "published": when_,
                    "summary": "West Bengal State Electricity Transmission Co. " + nit, "publisher": "WBSETCL",
                    "category": "Tender", "dated_by": "notice"})
    return out


def fetch_powergrid_awards(src, state):
    """POWERGRID's 'Award of Contract' list: who won each big package, for how much, and who else qualified."""
    seen = set(state.get("pg_aoc_seen", []))
    soup = BeautifulSoup(S.get(PG + "view-published-aoc.aspx", timeout=90).text, "lxml")
    todo = []
    for tr in soup.find_all("tr")[1:400]:
        tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        a = tr.find("a", href=re.compile("aoc-details"))
        m = re.search(r"Ref No:\s*(\S+)", " ".join(tds))
        if not a or not m or len(tds) < 3 or tds[1] in seen:
            continue
        ref = m.group(1)
        if ref.startswith("CC/") and not (ref.split("/") + ["", "", ""])[2].startswith(("S-", "G-MISC", "G-IT")):
            todo.append((tds[1], ref, a["href"]))
    out = []
    for aoc, ref, href in todo[:src.get("per_run", 25)]:
        try:
            d = {}
            for row in BeautifulSoup(S.get(PG + href, timeout=60).text, "lxml").find_all("tr"):
                cells = [td.get_text(" ", strip=True) for td in row.find_all(["td", "th"])]
                for k, v in zip(cells[0::2], cells[1::2]):
                    d[k.strip()] = v.strip()
        except Exception as ex:
            log("   powergrid aoc failed:", aoc, str(ex)[:100])
            continue
        seen.add(aoc)
        title, l1 = d.get("Tender Title") or ref, d.get("L1 Bidder Name", "").replace("M/s.", "").replace("M/s", "").strip(" .")
        if not l1 or PG_MINOR.search(title):
            continue
        try:
            value = float(d.get("Contract Value") or 0) / 1e7
        except ValueError:
            value = 0
        bits = [d.get("Tender Description") or title]
        if value:
            bits.append("Contract value ₹%s crore." % ("{:,.2f}".format(value)))
        if d.get("No Of Bids"):
            bits.append("Bids: %s." % d["No Of Bids"])
        for k in ("Parties Qualified", "Parties Not Qualified"):
            if d.get(k):
                bits.append("%s: %s." % (k.replace("Parties ", "").capitalize(), d[k]))
        if d.get("Completion Date"):
            c = pg_date(d["Completion Date"])
            bits.append("Completion due %s." % (c.strftime("%b %Y") if c else d["Completion Date"]))
        bits.append("Ref %s." % ref)
        out.append({"title": "POWERGRID awards %s to %s" % (title, l1), "url": PG + href,
                    "published": pg_date(d.get("Contract Date", "")), "summary": " ".join(bits)[:600],
                    "publisher": "POWERGRID", "category": "Award of contract", "company_text": l1})
        time.sleep(0.7)
    state["pg_aoc_seen"] = sorted(seen, key=lambda x: -int(x) if x.isdigit() else 0)[:5000]
    return out


# ---------------------------------------------------------------- CTUIL: schemes approved by NCT / MoP
NCT_ROW = re.compile(r"(?:^|\s)(?:\d{1,2}|[IVX]{1,4})\.?\s+(?P<name>[A-Z(][^\n]{15,420}?)\s+"
                     r"(?P<mode>Under\s+RTM\s+through\s+(?P<agency>.{2,60}?)|(?:Through|Under|By)\s+TBCB(?:\s+route)?"
                     r"(?:\s+(?:through|by|with\s+BPC)\s+(?P<bpc>[A-Za-z ]{3,25}?))?)\s+(?:Rs\.?\s*)?"
                     r"(?P<cost>\d[\d,]*(?:\.\d+)?)(?:\s*(?P<unit>crores?|cr)\b|/-)?", re.I)


def nct_rows(text):
    flat = re.sub(r"\s+", " ", text)
    flat = flat[flat.find("Estimated"):] if "Estimated" in flat else flat
    out = []
    for m in NCT_ROW.finditer(flat):
        name = re.sub(r"^(Name of the scheme.*?timeframe\s*)", "", m.group("name"), flags=re.I).strip(" .:-")
        name = re.split(r"\s+Implementation\s+Mode\s+Estimated.*?timeframe\s+(?:\d{1,2}|[IVX]+)\.?\s+", name)[-1]
        if re.search(r"\bmonths?\b|allocation|terrain", name):  # tail of the previous row: keep the text after its number
            name = re.split(r"\s(?:\d{1,2}|[IVX]{1,4})\.?\s(?=[A-Z])", name)[-1]
        if len(name) < 15 or re.search(r"broad scope|name of scheme|\bmonths?\b", name, re.I):
            continue
        cost = float(m.group("cost").replace(",", ""))
        if m.group("unit") is None and "/-" in m.group(0):
            cost = cost / 1e7  # stated in rupees
        mode = "RTM" if "RTM" in m.group("mode").upper() else "TBCB"
        agency = (m.group("agency") or m.group("bpc") or "").strip(" .")
        out.append({"name": name[:300], "mode": mode, "agency": agency, "cost_cr": round(cost, 2)})
    seen, uniq = set(), []
    for r in out:
        k = r["name"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


def fetch_ctuil_nct(src, state):
    """CTUIL's page of NCT / Ministry of Power letters: each new ISTS scheme, its route (RTM or TBCB),
    implementing agency or bid process coordinator, and estimated cost."""
    base = "https://www.ctuil.in/ists-schemes"
    soup = BeautifulSoup(S.get(base, timeout=60).text, "lxml")
    seen = set(state.get("nct_seen2", []))
    out, done = [], 0
    for tr in soup.find_all("tr"):
        tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        a = tr.find("a", href=re.compile(r"\.pdf$", re.I))
        if len(tds) < 3 or not a or not re.search(r"NCT|MoP|Ministry", tds[2]):
            continue
        url = requests.compat.urljoin(base, a["href"]).replace(" ", "%20")
        when_ = date_in(tds[1].replace("-", "."))
        if url in seen or (when_ and when_ < NOW - dt.timedelta(days=src.get("days", 400))) or done >= 6:
            continue
        done += 1
        try:
            from pypdf import PdfReader
            import io
            data = S.get(url, timeout=90).content
            pdf = PdfReader(io.BytesIO(data))
            text = "\n".join((pg.extract_text() or "") for pg in pdf.pages[:10])
            if len(text.strip()) < 200:
                text = ocr_pdf(data, pages=4) or text  # scanned letter
        except Exception as ex:
            log("   nct pdf failed:", url[-60:], str(ex)[:80])
            continue
        rows = nct_rows(text)
        import shutil
        if rows or shutil.which("tesseract") or len(text.strip()) > 200:
            seen.add(url)  # a scanned letter is retried on a run that has OCR
        meeting = re.search(r"(\d{1,2})(?:st|nd|rd|th)\s*(?:meeting of\s*)?NCT|NCT\s*(?:in its\s*)?(\d{1,2})(?:st|nd|rd|th)", tds[2] + " " + text[:3000])
        mt = (meeting.group(1) or meeting.group(2)) if meeting else None
        for r in rows:
            how = ("RTM, by " + r["agency"]) if r["mode"] == "RTM" and r["agency"] else \
                  ("TBCB" + (", bid run by " + r["agency"] if r["agency"] else ""))
            out.append({"title": "NCT approves %s (%s, est. ₹%s crore)" % (r["name"], how, "{:,.2f}".format(r["cost_cr"]).rstrip("0").rstrip(".")),
                        "url": url + "#" + re.sub(r"[^a-z0-9]+", "-", r["name"].lower())[:60],
                        "published": when_, "dated_by": "notice", "publisher": "CTUIL / CEA",
                        "summary": "%s. Approved%s; route: %s. Estimated cost ₹%s crore. Source: %s." % (
                            r["name"], (" in the %sth NCT meeting" % mt) if mt else "", how, r["cost_cr"], tds[2]),
                        "category": "NCT approval", "nct": r})
        if not rows:
            log("   nct: no scheme table read from", tds[2][:70], "(may be a scanned letter)")
    state["nct_seen2"] = sorted(seen)[-400:]
    return out


# ---------------------------------------------------------------- NSE XBRL filings
XBRL_KEEP = re.compile(r"order|contract|consideration|size|value|amount|awarding|awarded|counter ?party|nature|description|"
                       r"period|execution|domestic|international|project|scope|customer|entity", re.I)
XBRL_SKIP = re.compile(r"symbol|isin|scrip|code|date|time|identifier|schema|whether|signatory|designation|"
                       r"^name of (the )?company$|reporting|currency|unit|decimals", re.I)


def label_of(tag):
    tag = tag.split("}")[-1].split(":")[-1]
    words = re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", tag).strip()
    return words[:1].upper() + words[1:].lower()


def find_nse_pdf(it, sym):
    """Look up the same filing in NSE's announcement list for the company and return its PDF, if NSE has one."""
    try:
        r = S.get("https://www.nseindia.com/api/corporate-announcements?index=equities&symbol=" + quote(sym), timeout=30,
                  headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
        r.raise_for_status()
        rows = r.json()
    except Exception as ex:
        log("   nse lookup failed:", sym, ex)
        return None
    when_ = parse_iso(it.get("published")) or parse_iso(it["first_seen"])
    subject = (it["title"].split(" – ", 1)[-1]).lower()
    best = None
    for row in rows[:60]:
        pdf = row.get("attchmntFile") or ""
        if not pdf.lower().endswith(".pdf"):
            continue
        try:
            d = dt.datetime.strptime(row.get("an_dt", ""), "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
        except ValueError:
            continue
        gap = abs((d - when_).total_seconds()) if when_ else 0
        if gap > 2 * 86400:
            continue
        desc = (row.get("desc") or "").lower()
        words = set(re.findall(r"[a-z]{4,}", desc))
        score = len(words & set(re.findall(r"[a-z]{4,}", subject))) - gap / 86400
        if words and score > 0 and (best is None or score > best[0]):
            best = (score, pdf)
    return best[1] if best else None


def enrich_xbrl(it, by_id):
    """NSE sometimes links the machine-readable XBRL file. Point the item at the company's NSE announcements page
    instead, and copy the useful XBRL fields (order value, counterparty, description) into the item."""
    xml_url = it["url"]
    sym = next((by_id[c].get("nse") for c in it.get("companies", []) if by_id[c].get("nse")), None)
    it["xbrl_url"] = xml_url
    it["url"] = ("https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=" + quote(sym)) if sym \
        else "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
    if sym:
        pdf = find_nse_pdf(it, sym)
        if pdf:
            it["url"], it["pdf_found"] = pdf, True
    try:
        r = S.get(xml_url, timeout=30, headers={"Referer": "https://www.nseindia.com/"})
        r.raise_for_status()
        soup = BeautifulSoup(r.content, "xml")
    except Exception as ex:
        log("   xbrl fetch failed:", xml_url, ex)
        return
    details, seen = [], set()
    for el in soup.find_all(True):
        if el.find(True) is not None:
            continue  # only leaf elements
        val = clean(el.get_text(" "))
        lab = label_of(el.name)
        if not val or len(val) > 500 or val.lower() in ("na", "nil", "-", "not applicable", "false", "true"):
            continue
        if not XBRL_KEEP.search(lab) or XBRL_SKIP.search(lab) or (lab, val) in seen:
            continue
        seen.add((lab, val))
        details.append([lab, val])
        if len(details) >= 8:
            break
    if details:
        it["details"] = details
        txt = " ".join(v for _, v in details)
        it["summary"] = "; ".join("%s: %s" % (k, v) for k, v in details)[:400]
        it["kv"] = sorted(set(it.get("kv", [])) | set(rules.voltages(txt)))
        v = rules.value_crore(txt)
        if v:
            it["value_cr"] = v
        if re.search(r"bagging|receiving of orders", it["title"], re.I):  # decide grid vs non-grid order from the filing's own fields
            div = any(by_id[c].get("diversified") for c in it.get("companies", []) if c in by_id)
            if rules.STRONG_GRID_RE.search(txt):
                it["tab"] = "awards"
            elif rules.NON_GRID_RE.search(txt) or div:
                it["tab"] = "filings"


# ---------------------------------------------------------------- tagging
def tag(raw, src, ccomp, by_id):
    text = " ".join(x for x in (raw["title"], raw.get("summary", ""), raw.get("category", "")) if x)
    is_filing = src["type"] in ("bse", "nse_rss", "nse_api")
    if is_filing:
        comps = rules.match_companies(raw.get("company_text", ""), ccomp)
        if not comps:
            return None  # filing from a company we do not track
        if rules.NOISE_RE.search(text):
            return None
        comps = list(dict.fromkeys(comps + rules.match_companies(text, ccomp)))
    elif src["type"] == "powergrid_awards":
        comps = rules.match_companies(raw["title"], ccomp)  # owner + winner only (other bidders are in the summary)
    else:
        comps = rules.match_companies(text, ccomp)
        if raw.get("require_company") and not comps:
            return None
        if rules.NEWS_NOISE_RE.search(text):
            return None
        if src["type"] == "gnews_companies" and not rules.GRID_RE.search(text) and \
                not any(by_id[c]["segment"] in ("transformer", "conductor", "tower") for c in comps):
            return None
        if src["type"] in ("gnews", "gnews_companies", "rss") and not rules.GRID_RE.search(text) and not comps:
            return None
        if src.get("require_grid") and not rules.GRID_RE.search(text):
            return None
        if rules.FOREIGN_RE.search(text) and not rules.INDIA_RE.search(text) and not comps:
            return None  # foreign story with no India angle and none of our companies
        if src["type"] == "page" and (rules.NOT_TENDER_RE.search(text) or NAV_RE.search(raw["title"])):
            return None

    award = bool(rules.AWARD_RE.search(text)) and not rules.NOT_AWARD_RE.search(text)
    foreign = bool(rules.FOREIGN_RE.search(text)) and not rules.INDIA_RE.search(text)
    # a grid order needs grid words when it comes from a diversified company or names non-grid work
    grid_strong = bool(rules.STRONG_GRID_RE.search(text))
    if award and not grid_strong and (rules.NON_GRID_RE.search(text) or any(by_id[c].get("diversified") for c in comps)):
        award = False
    if award and rules.NON_GRID_RE.search(raw["title"]) and not rules.STRONG_GRID_RE.search(raw["title"]):
        award = False
    tab = src["tab"]
    if tab == "filings":
        if award or (re.search(r"bagging|receiving of order|award of (order|contract)|contracts?\b", raw.get("category", ""), re.I) and
                     not any(by_id[c].get("diversified") for c in comps)):
            tab = "awards"
    elif tab == "news" and not foreign:
        if award and (comps or rules.ROUTE_TAGS[0][1].search(text)) and rules.GRID_RE.search(text) or \
                (award and any(by_id[c]["segment"] in ("transformer", "conductor", "tower", "epc") for c in comps)):
            tab = "awards"
        elif rules.TENDER_RE.search(text) and rules.GRID_RE.search(text):
            tab = "tenders"
        elif rules.POLICY_RE.search(text) and grid_strong:
            tab = "policy"

    pub0 = raw.get("published")
    if not RETAGGING and pub0 and pub0 < NOW - dt.timedelta(days=30) and src["type"] not in ("page", "nse_rss", "nse_api", "bse", "ctuil_nct") \
            and tab not in ("awards", "tenders"):
        return None  # an old news/policy article resurfacing in a search feed (old orders are kept as history)

    topics = [name for name, r in rules.TOPICS if r.search(text)]
    route = [name for name, r in rules.ROUTE_TAGS if r.search(text)]
    if src.get("scope") == "TBCB" and "TBCB" not in route:
        route.append("TBCB")
    scope = []
    if rules.ISTS_RE.search(text):
        scope.append("ISTS")
    if rules.STATE_RE.search(text) or any(by_id[c]["segment"] == "state" for c in comps):
        scope.append("State")
    states = [s for s, r in rules.STATE_RES if r.search(text)]
    segs = sorted({by_id[c]["segment"] for c in comps})

    pub = raw.get("published")
    return {
        "id": item_id(raw.get("url"), raw["title"]),
        "title": raw["title"],
        "url": raw.get("url"),
        "summary": raw.get("summary", ""),
        "source": src["id"],
        "publisher": raw.get("publisher") or src["name"],
        "published": iso(pub),
        "first_seen": iso(NOW),
        "dated_by": raw.get("dated_by", "source" if pub else "first-seen"),
        "tab": tab,
        "companies": comps,
        "segments": segs,
        "topics": topics,
        "route": route,
        "scope": scope,
        "states": states,
        "kv": rules.voltages(text),
        "value_cr": rules.smart_value(text)[0],
        "category": raw.get("category", ""),
        **({"nct": raw["nct"]} if raw.get("nct") else {}),
    }


# ---------------------------------------------------------------- dedupe
STOP = set("the a an of to in for and on at by with from as is are be its india indian ltd limited rs crore cr".split())


def tokens(title):
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP and len(w) > 1}


GENERIC = set("transmission power grid project projects scheme system order orders contract contracts crore india indian "
              "worth wins bags secures approves approval approved government govt company corporation limited share shares "
              "energy renewable solar wind substation line lines kv mva new plan state central ministry worth billion".split())


RULES_VERSION = 3
OFFICIAL_LISTS = {"ctuil-nct", "pg-awards", "pg-tenders", "wbsetcl"}  # bump after changing tagging/dedupe rules
RETAGGING = False
PAGE_SRCS = set()  # official tender pages: each document stays its own item
DF = collections.Counter()  # how many titles use each word; filled from the archive before deduping
COMPANY_WORDS = set()


def learn_words(items, companies):
    DF.clear()
    items = list(items)
    DF["__n__"] = len(items)
    for it in items:
        DF.update(set(re.findall(r"[a-z]{3,}", it["title"].lower())))
    for c in companies:
        for a in [c["name"]] + c.get("aliases", []):
            COMPANY_WORDS.update(re.findall(r"[a-z]{3,}", a.lower()))


def distinct(title):
    """Specific words that identify a story (place or project names like 'leh', 'khavda'): uncommon in our archive."""
    return {w for w in re.findall(r"[a-z]{3,}", title.lower())
            if w not in GENERIC and w not in STOP and w not in COMPANY_WORDS and 0 < DF[w] <= max(20, DF['__n__'] // 50)}


def near_duplicate(item, recent):
    """Same story from another outlet: similar title, or same company + same value/strong overlap within 4 days."""
    t = tokens(item["title"])
    if len(t) < 3:
        return None
    when_ = parse_iso(item.get("published")) or parse_iso(item["first_seen"])
    for other in reversed(recent):
        if other is item or {"bse", "nse", "nse-api"} & {other["source"], item["source"]}:
            continue
        cross = other["tab"] != item["tab"]
        if item["source"] == other["source"] and item["source"] in OFFICIAL_LISTS:
            continue  # separate rows of one official list are separate schemes/awards
        ow = parse_iso(other.get("published")) or parse_iso(other["first_seen"])
        if when_ and ow and abs((when_ - ow).total_seconds()) > 6 * 86400:
            continue
        o = other.get("_tok")
        if o is None:
            o = other["_tok"] = tokens(other["title"])
        if not o:
            continue
        j = len(t & o) / len(t | o)
        same_co = item["companies"] and set(item["companies"]) & set(other.get("companies") or [])
        same_val = item.get("value_cr") and other.get("value_cr") and \
            abs(item["value_cr"] - other["value_cr"]) <= 0.08 * max(item["value_cr"], other["value_cr"])
        rare = distinct(item["title"]) & distinct(other["title"])
        if item.get("value_cr") and other.get("value_cr") and not same_val:
            rare = set()  # different amounts = different stories
        # same specific place/project word plus the same value, company or wording = same story (even across tabs)
        story = same_val and item["value_cr"] >= 100 and (rare or same_co or j >= 0.3) and \
            item["source"] not in PAGE_SRCS and other["source"] not in PAGE_SRCS
        if story or (not cross and (j >= 0.6 or (same_co and (same_val or j >= 0.25)))):
            return other
    return None


TAB_RANK = {"awards": 0, "tenders": 1, "policy": 2, "filings": 3, "news": 4}


def merge_into(dup, it):
    if TAB_RANK.get(it["tab"], 9) < TAB_RANK.get(dup["tab"], 9):
        dup["tab"] = it["tab"]  # the story belongs in its most specific tab
    also = dup.setdefault("also", [])
    if len(also) < 8 and it["url"] not in [a["url"] for a in also] and it["url"] != dup["url"]:
        also.append({"publisher": it["publisher"], "url": it["url"]})


def dedupe_all(items):
    kept, out = [], {}
    for it in sorted(items.values(), key=lambda x: x.get("published") or x["first_seen"]):
        d = near_duplicate(it, kept[-600:])
        if d is not None:
            merge_into(d, it)
            continue
        kept.append(it)
        out[it["id"]] = it
    for it in items.values():
        it.pop("_tok", None)
    return out


# ---------------------------------------------------------------- main
def load_archive():
    items = {}
    if os.path.isdir(ARCHIVE_DIR):
        for fn in sorted(os.listdir(ARCHIVE_DIR)):
            if fn.endswith(".json"):
                with open(os.path.join(ARCHIVE_DIR, fn), encoding="utf-8") as f:
                    month = json.load(f)  # fail loudly: never overwrite a damaged archive with less data
                for it in month:
                    items[it["id"]] = it
    return items


def retag_all(items, cfg, ccomp, by_id):
    """Apply the current rules to every archived item (rules change; the archive should follow)."""
    srcs = {x["id"]: x for x in cfg["sources"]}
    out = {}
    global NOW, RETAGGING
    real_now, RETAGGING = NOW, True
    for it in items.values():
        src = srcs.get(it["source"])
        if not src:
            out[it["id"]] = it
            continue
        NOW = parse_iso(it["first_seen"])  # judge 'old article' against when we first saw it
        raw = {"title": it["title"], "url": it["url"], "published": parse_iso(it.get("published")),
               "summary": it.get("summary", ""), "publisher": it.get("publisher"), "category": it.get("category", ""),
               "company_text": it["title"].split(" – ")[0] if src["type"] in ("bse", "nse_rss", "nse_api") else "",
               "require_company": src["type"] == "gnews_companies", "dated_by": it.get("dated_by")}
        n = tag(raw, src, ccomp, by_id)
        if n is None or (src["type"] == "wbsetcl" and not wb_keep(it["title"].replace("WBSETCL tender: ", ""))):
            continue
        for k in ("id", "first_seen", "url", "also", "details", "xbrl_url", "pdf_found", "detail_checked", "nct"):
            if it.get(k) is not None:
                n[k] = it[k]
        if it.get("details"):  # XBRL filings: keep the decision made from the filing's own fields
            n["value_cr"] = it.get("value_cr")
            txt = " ".join(v for _, v in it["details"])
            div = any(by_id[c].get("diversified") for c in n["companies"] if c in by_id)
            if re.search(r"bagging|receiving of orders", n["title"], re.I):
                n["tab"] = "awards" if rules.STRONG_GRID_RE.search(txt) else ("filings" if (rules.NON_GRID_RE.search(txt) or div) else n["tab"])
        out[n["id"]] = n
    NOW, RETAGGING = real_now, False
    return out


def save_archive_full(items):
    for fn in os.listdir(ARCHIVE_DIR):
        if fn.endswith(".json"):
            os.remove(os.path.join(ARCHIVE_DIR, fn))
    save_archive(items)


def save_archive(items):
    months = {}
    for it in items.values():
        m = (it.get("first_seen") or "")[:7] or "unknown"
        months.setdefault(m, []).append({k: v for k, v in it.items() if not k.startswith("_")})
    for m, lst in months.items():
        lst.sort(key=lambda x: x.get("published") or x["first_seen"], reverse=True)
        save_json(os.path.join(ARCHIVE_DIR, m + ".json"), lst)


def run(offline=False):
    cfg = load_json(os.path.join(ROOT, "config", "sources.json"), {})
    cdoc = load_json(os.path.join(ROOT, "config", "companies.json"), {})
    companies = cdoc["companies"]
    by_id = {c["id"]: c for c in companies}
    ccomp = rules.compile_companies(companies)
    state = load_json(STATE_PATH, {})
    health = state.setdefault("health", {})
    items = load_archive()
    log("archive items:", len(items))
    learn_words(items.values(), companies)
    PAGE_SRCS.update(x["id"] for x in cfg["sources"] if x["type"] in ("page", "powergrid_tenders", "powergrid_awards", "wbsetcl", "ctuil_nct"))
    # when the tagging rules change, bump RULES_VERSION: the next run re-applies them to the whole archive
    rules_changed = state.get("rules_version") != RULES_VERSION
    if "--retag" in sys.argv or rules_changed:
        items = retag_all(items, cfg, ccomp, by_id)
        save_archive_full(items)
        log("after retag:", len(items))
    if "--dedupe" in sys.argv or rules_changed:
        items = dedupe_all(items)
        save_archive_full(items)
        log("after dedupe:", len(items))
        state["rules_version"] = RULES_VERSION
        save_json(STATE_PATH, state)

    recent = sorted((it for it in items.values()
                     if parse_iso(it["first_seen"]) and parse_iso(it["first_seen"]) > NOW - dt.timedelta(days=5)),
                    key=lambda x: x["first_seen"])
    added = 0
    if not offline:
        detail_srcs = {x["id"] for x in cfg["sources"] if x.get("detail_pages")}
        todo = [it for it in items.values() if it["source"] in detail_srcs and not it.get("detail_checked")
                and not it["url"].lower().endswith(".pdf")][:15]
        for it in todo:  # fill in descriptions for older notices, a few per run
            sc = next(x for x in cfg["sources"] if x["id"] == it["source"])
            desc = page_description(it["url"], sc.get("content_after"), sc.get("content_before"))
            it["detail_checked"] = True
            if desc:
                it["summary"] = desc[:600]
                m = PUBLISHED_RE.search(desc)
                pd = date_in(m.group(0)) if m else earliest_ymd(desc)
                if pd and not it.get("published"):
                    it["published"], it["dated_by"] = iso(pd), "notice"
        for it in items.values():  # repair older items that still point at raw XBRL files
            if (it.get("url") or "").lower().endswith(".xml") and not it.get("xbrl_url"):
                enrich_xbrl(it, by_id)
            elif it.get("xbrl_url") and not it.get("pdf_found") and \
                    parse_iso(it["first_seen"]) > NOW - dt.timedelta(days=3):  # NSE may add the PDF a bit later
                sym = next((by_id[c].get("nse") for c in it.get("companies", []) if c in by_id and by_id[c].get("nse")), None)
                pdf = find_nse_pdf(it, sym) if sym else None
                if pdf:
                    it["url"], it["pdf_found"] = pdf, True
        nse_seen = {nse_key(it) for it in items.values() if it["source"] in ("nse", "nse-api")}
        for src in cfg["sources"]:
            h = health.setdefault(src["id"], {})
            h["name"] = src["name"]
            h["tab"] = src["tab"]
            t0 = time.time()
            try:
                typ = src["type"]
                if typ == "gnews":
                    raws = fetch_gnews(src)
                elif typ == "gnews_companies":
                    raws = fetch_gnews_companies(src, companies)
                elif typ == "rss":
                    raws = fetch_rss(src)
                elif typ == "page":
                    raws = fetch_page(src, state)
                elif typ == "bse":
                    raws = fetch_bse(src, state)
                elif typ == "nse_rss":
                    raws = fetch_nse_rss(src)
                elif typ == "powergrid_tenders":
                    raws = fetch_powergrid_tenders(src)
                elif typ == "ctuil_nct":
                    raws = fetch_ctuil_nct(src, state)
                elif typ == "wbsetcl":
                    raws = fetch_wbsetcl(src)
                elif typ == "powergrid_awards":
                    raws = fetch_powergrid_awards(src, state)
                elif typ == "nse_api":
                    raws = fetch_nse_api(src, [c for c in companies if c.get("nse") and c.get("listed", True)])
                else:
                    raise ValueError("unknown source type " + typ)
                new = 0
                for raw in raws:
                    if not raw.get("title") or not raw.get("url"):
                        continue
                    if typ in ("nse_rss", "nse_api"):
                        k = nse_key(raw)
                        if k in nse_seen:
                            continue
                        nse_seen.add(k)
                    it = tag(raw, src, ccomp, by_id)
                    if it is None or it["id"] in items:
                        continue
                    if it["url"].lower().endswith(".xml"):
                        enrich_xbrl(it, by_id)
                    dup = near_duplicate(it, recent)
                    if dup is not None:
                        merge_into(dup, it)
                        continue
                    items[it["id"]] = it
                    recent.append(it)
                    new += 1
                added += new
                h.update(status="ok", fetched=len(raws), new=new, last_ok=iso(NOW), error=None,
                         seconds=round(time.time() - t0, 1))
                log("ok  %-22s fetched=%-4d new=%d" % (src["id"], len(raws), new))
            except Exception as ex:
                h.update(status="error", error=("%s: %s" % (type(ex).__name__, ex))[:300], last_error=iso(NOW),
                         seconds=round(time.time() - t0, 1))
                log("ERR %-22s %s" % (src["id"], h["error"]))
                traceback.print_exc(limit=1)
            time.sleep(0.5)
        state["last_run"] = iso(NOW)
        save_json(STATE_PATH, state)
        save_archive(items)
    log("new items:", added, "total:", len(items))
    build_site(items, cdoc, state)
    try:
        import tracker
        tracker.run(items, online=not offline)
    except Exception as ex:  # the tracker must never stop the main site from updating
        log("ERR tracker", type(ex).__name__, ex)
        traceback.print_exc(limit=3)


def add_facts(row):
    """Smart chips, recomputed on every build so rule changes apply to the whole archive."""
    det = " ".join(v for _, v in row.get("details", []))
    text = " ".join(x for x in (row["title"], row.get("summary", ""), det, row.get("category", "")) if x)
    row["kind"] = rules.kind_of(text, row["tab"], row["title"])
    caps = rules.capacities(text)
    if caps:
        row["cap"] = caps
    km = rules.length_km(text)
    if km:
        row["len"] = km
    v, approx, annual = rules.smart_value(det or text)
    if not v and det:
        v, approx, annual = rules.smart_value(text)
    if v:
        row["value_cr"] = v
        if approx:
            row["v_approx"] = 1
        if annual:
            row["v_annual"] = 1
    else:
        row.pop("value_cr", None)
    kv = set(row.get("kv", [])) | set(rules.voltages(text))
    if kv:
        row["kv"] = sorted(kv)


def build_site(items, cdoc, state):
    cutoff = NOW - dt.timedelta(days=SITE_DAYS)
    keep = []
    for it in items.values():
        d = parse_iso(it.get("published")) or parse_iso(it["first_seen"])
        if d and d >= cutoff:
            row = {k: v for k, v in it.items() if v not in (None, "", []) and not k.startswith("_")}
            add_facts(row)
            keep.append(row)
    keep.sort(key=lambda x: x.get("published") or x["first_seen"], reverse=True)
    save_json(os.path.join(SITE_DATA, "items.json"), keep, compact=True)
    counts = {}
    for it in keep:
        for c in it.get("companies", []):
            counts[c] = counts.get(c, 0) + 1
    meta = {
        "generated": iso(NOW),
        "last_run": state.get("last_run"),
        "segments": cdoc["segments"],
        "companies": [{"id": c["id"], "name": c["name"], "segment": c["segment"], "nse": c.get("nse"),
                       "listed": c.get("listed"), "count": counts.get(c["id"], 0)} for c in cdoc["companies"]],
        "health": state.get("health", {}),
        "total_archive": len(items),
    }
    save_json(os.path.join(SITE_DATA, "meta.json"), meta)
    write_feed(keep)
    log("site items:", len(keep))


def write_feed(items):
    top = [i for i in items if i["tab"] in ("tenders", "awards")][:60]
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>',
             "<title>Grid Radar: tenders and orders</title>",
             "<link>https://example.invalid/</link>",
             "<description>New power grid tenders and order wins in India</description>"]
    for i in top:
        d = parse_iso(i.get("published")) or parse_iso(i["first_seen"])
        parts.append("<item><title>%s</title><link>%s</link><guid isPermaLink=\"false\">%s</guid><pubDate>%s</pubDate>"
                     "<category>%s</category></item>" % (html.escape(i["title"]), html.escape(i["url"]), i["id"],
                                                         format_datetime(d), i["tab"]))
    parts.append("</channel></rss>")
    with open(os.path.join(ROOT, "site", "feed.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


if __name__ == "__main__":
    run(offline="--offline" in sys.argv)
