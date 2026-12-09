"""Tender tracker: one card per transmission scheme, following it through its stages.

Stages: coming (survey / consultant appointed, bid not out yet) -> open (RFP out, deadline ahead) -> extended (deadline
pushed) -> closed (deadline passed / bids being evaluated) -> result (result / LoI / SPV transfer published).
Everything comes from the bid agencies' own public pages and notices (RECPDCL, PFCCL). PDFs are read with pypdf.
"""
import datetime as dt
import hashlib
import io
import json
import os
import re
import time

from bs4 import BeautifulSoup

import radar
import rules

CACHE_PATH = os.path.join(radar.ROOT, "data", "tracker_cache.json")
OUT_PATH = os.path.join(radar.SITE_DATA, "tracker.json")
IST = radar.IST
NOW = radar.NOW
log = radar.log

DATE_RX = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?[.\-/ ]+(\d{1,2}|Jan\w*|Feb\w*|Mar\w*|Apr\w*|May|Jun\w*|Jul\w*|Aug\w*|Sep\w*|Oct\w*|Nov\w*|Dec\w*)"
                     r"[.\-/, ]+(20\d{2})(?!\d)", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DEADLINE_KEY = re.compile(r"(last date|due date|bid submission|submission of (the )?(rfp|bids?|response)|rfp bid|bid due|"
                          r"closing date|deadline|submission date|on or before)", re.I)
EST_COST_RE = re.compile(r"estimated (project |transmission )?cost[^.]{0,80}?(?:Rs\.?|INR|₹)\s?([\d,]+(?:\.\d+)?)\s*(crores?|cr|lakhs?)", re.I)

STAGE_RULES = [  # checked against document labels, newest knowledge wins in this order
    ("result", re.compile(r"\bresult|letter of intent|\bLoI\b|successful bidder|transfer of spv|share purchase .*executed|"
                          r"selected bidder|award", re.I)),
    ("closed", re.compile(r"qualif|opening of (initial|financial)|initial offer|e-?reverse auction|technical bids? (opened|evaluation)|"
                          r"bid opening|evaluation", re.I)),
    ("extended", re.compile(r"extension|extended|revised (schedule|date)|postpone|deferred", re.I)),
    ("open", re.compile(r"\bRFP\b|request for proposal|\bNIT\b|notice inviting|bid document", re.I)),
    ("coming", re.compile(r"survey|technical consultant|consultant for|spv incorporat|incorporation of spv", re.I)),
]


def load_cache():
    return radar.load_json(CACHE_PATH, {"pdf": {}, "pages": {}, "schemes": {}})


def parse_date(text):
    m = DATE_RX.search(text)
    if not m:
        return None
    d, mo, y = m.group(1), m.group(2), m.group(3)
    try:
        mo_i = int(mo) if mo.isdigit() else MONTHS[mo[:3].lower()]
        return dt.datetime(int(y), mo_i, int(d), 17, 0, tzinfo=IST)
    except (ValueError, KeyError):
        return None


def pdf_text(url, cache, max_pages=4):
    """Text of the first pages of a PDF, cached forever by URL."""
    c = cache["pdf"]
    if url in c:
        return c[url]
    try:
        from pypdf import PdfReader
        r = radar.S.get(url, timeout=60, stream=True)
        r.raise_for_status()
        data = r.raw.read(8_000_000, decode_content=True)
        reader = PdfReader(io.BytesIO(data))
        text = " ".join((reader.pages[i].extract_text() or "") for i in range(min(max_pages, len(reader.pages))))
        text = re.sub(r"\s+", " ", text)[:20000]
    except Exception as ex:
        log("   pdf read failed:", url[-80:], type(ex).__name__, str(ex)[:80])
        text = ""
    c[url] = text
    time.sleep(0.5)
    return text


def deadline_from(text):
    """Latest date that appears just after a 'last date / bid submission' phrase."""
    best = None
    for m in DEADLINE_KEY.finditer(text):
        window = text[m.end(): m.end() + 220]
        for dm in DATE_RX.finditer(window):
            d = parse_date(dm.group(0))
            if d and dt.datetime(2015, 1, 1, tzinfo=IST) < d < NOW + dt.timedelta(days=400):
                if best is None or d > best:
                    best = d
            break  # only the first date after each phrase
    return best


def doc_date(label, url):
    d = radar.date_in(url + " " + label) or radar.earliest_ymd(url)
    return d


# ---------------------------------------------------------------- agency pages
def recpdcl_schemes(cache):
    r = radar.S.get("https://www.recpdcl.in/rectpcltender", timeout=40)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for tr in soup.find_all("tr"):
        strong = tr.find(["strong", "b"])
        links = tr.find_all("a", href=True)
        if not strong or not links:
            continue
        heading = radar.clean(strong.get_text(" "))
        if len(heading) < 20:
            continue
        docs = []
        for a in links:
            label = radar.clean(a.get_text(" ")) or "Document"
            href = radar.urljoin(r.url, a["href"].strip())
            d = doc_date(label, href)
            docs.append({"label": label, "url": href, "date": radar.iso(d)})
        out.append({"agency": "RECPDCL", "heading": heading, "page": "https://www.recpdcl.in/rectpcltender", "docs": docs})
    return out


def pfccl_schemes(cache):
    r = radar.S.get("https://www.pfcclindia.com/", timeout=40)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    ids = []
    for a in soup.find_all("a", href=True):
        m = re.search(r"newsDetails\.php\?ID=(\d+)", a["href"])
        t = radar.clean(a.get_text(" "))
        if m and re.search(r"proposal|transmission|survey|consultant|kV|REZ|S/s", t, re.I) and m.group(1) not in ids:
            ids.append(m.group(1))
    out = []
    for pid in sorted(ids, key=int, reverse=True)[:45]:
        url = "https://www.pfcclindia.com/newsDetails.php?ID=" + pid
        pc = cache["pages"].get(url)
        age = (NOW - radar.parse_iso(pc["fetched"])).total_seconds() / 3600 if pc else 1e9
        if pc is None or (age > 20 and not pc.get("final")):
            try:
                pr = radar.S.get(url, timeout=30)
                pr.raise_for_status()
                ps = BeautifulSoup(pr.text, "html.parser")
                for t in ps(["script", "style"]):
                    t.decompose()
                text = radar.clean(ps.get_text(" "))
                text = text.split("News & Events", 1)[-1].split("PFC Consulting Limited, All rights", 1)[0]
                docs = []
                for a in ps.find_all("a", href=True):
                    href = radar.urljoin(pr.url, a["href"].strip())
                    label = radar.clean(a.get_text(" ")).replace("(pdf file)", "").strip()
                    if re.search(r"\.pdf$", href, re.I) and label:
                        docs.append({"label": label, "url": href, "date": radar.iso(doc_date(label, href))})
                heading = re.split(r"\s(?:Notice|Amendment|NIT|RFP|TSA|SPA|SLD|\d{8})\b", text, 1)[0].strip()
                pc = {"fetched": radar.iso(NOW), "heading": heading[:400], "docs": docs,
                      "final": any(re.search(r"result|LoI|letter of intent|transfer", d["label"], re.I) for d in docs)}
                cache["pages"][url] = pc
                time.sleep(0.7)
            except Exception as ex:
                log("   pfccl page failed:", url, ex)
                if pc is None:
                    continue
        out.append({"agency": "PFCCL", "heading": pc["heading"], "page": url, "docs": pc["docs"]})
    return out


# ---------------------------------------------------------------- building cards
def scheme_name(heading):
    m = re.search(r"[“\"]\s*([^”\"]{8,300})[”\"]", heading)
    name = m.group(1) if m else radar.tidy_heading(heading)
    return re.sub(r"\s+", " ", name).strip(" .,-")


def scope_of(heading):
    if re.search(r"intra-?state", heading, re.I):
        return "State"
    if re.search(r"inter-?state|ISTS|inter-?regional", heading, re.I):
        return "ISTS"
    return ""


def build_card(raw, cache, award_items):
    heading = raw["heading"]
    name = scheme_name(heading)
    docs = sorted(raw["docs"], key=lambda d: d.get("date") or "")
    labels = " | ".join(d["label"] for d in docs) + " | " + heading
    stage = "open"
    for st, rx_ in STAGE_RULES:
        if rx_.search(labels):
            stage = st
            break
    # read deadlines from notices (NIT / extension / corrigendum), newest first
    deadline, deadline_src = None, None
    est = None
    readable = [d for d in docs if re.search(r"NIT|notice|extension|corrigendum|amendment", d["label"], re.I)
                and not re.search(r"hindi", d["label"], re.I) and d["url"].lower().endswith(".pdf")]
    for d in sorted(readable, key=lambda d: d.get("date") or "", reverse=True)[:4]:
        text = pdf_text(d["url"], cache)
        dl = deadline_from(text)
        if dl and (deadline is None or dl > deadline):
            deadline, deadline_src = dl, d
        if est is None:
            m = EST_COST_RE.search(text)
            if m:
                est = rules.value_crore("Rs " + m.group(1) + " " + m.group(2))
    rfp_dates = [radar.parse_iso(d["date"]) for d in docs if d.get("date") and re.search(r"RFP|NIT", d["label"], re.I)]
    first = min([radar.parse_iso(d["date"]) for d in docs if d.get("date")] or [None]) if docs else None
    last = max([radar.parse_iso(d["date"]) for d in docs if d.get("date")] or [None]) if docs else None
    if stage in ("open", "extended") and deadline and deadline < NOW:
        stage = "closed"
    if stage == "open" and deadline is None and first and first < NOW - dt.timedelta(days=120):
        stage = "closed"  # old RFP with no readable deadline: assume bidding is over
    text_all = name + " " + heading
    card = {
        "id": hashlib.sha1((raw["agency"] + name.lower()).encode()).hexdigest()[:12],
        "name": name,
        "agency": raw["agency"],
        "route": "TBCB",
        "scope": scope_of(heading),
        "stage": stage,
        "deadline": radar.iso(deadline),
        "deadline_doc": deadline_src and {"label": deadline_src["label"], "url": deadline_src["url"]},
        "rfp_date": radar.iso(min(rfp_dates)) if rfp_dates else radar.iso(first),
        "updated": radar.iso(last),
        "page": raw["page"],
        "kv": rules.voltages(text_all),
        "cap": rules.capacities(text_all),
        "len": rules.length_km(text_all),
        "est_cost_cr": est,
        "states": [s for s, r in rules.STATE_RES if r.search(text_all)],
        "docs": [{"label": d["label"], "url": d["url"], "date": d.get("date")} for d in docs if not re.search(r"hindi", d["label"], re.I)][-12:],
    }
    res = [d for d in docs if STAGE_RULES[0][1].search(d["label"])]
    if res:
        card["result_doc"] = {"label": res[-1]["label"], "url": res[-1]["url"]}
    win = match_award(name, award_items)
    if win:
        card["winner"] = win
        if card["stage"] != "result":
            card["stage"] = "result"
    return card


STOPW = set("transmission system scheme project power for of the and in at to with from associated part phase evacuation "
            "establishment augmentation network expansion substation s/s kv mva gw mw line lines re rez ists intra inter state "
            "strengthening integration new along d/c bays".split())


def key_tokens(text):
    return {w for w in re.findall(r"[a-z][a-z\-]{3,}", text.lower()) if w not in STOPW}


def match_award(name, award_items):
    """Find an Awards & Orders item that names this scheme (shares 2+ distinctive place words) and a company."""
    want = key_tokens(name)
    if len(want) < 1:
        return None
    best = None
    for it in award_items:
        have = key_tokens(it["title"] + " " + it.get("summary", ""))
        common = want & have
        need = 2 if len(want) >= 2 else 1
        if len(common) >= need and it.get("companies"):
            score = len(common)
            if best is None or score > best[0]:
                best = (score, it)
    if not best:
        return None
    it = best[1]
    return {"companies": it["companies"], "title": it["title"], "url": it["url"], "item": it["id"]}


def run(items, online=True):
    cache = load_cache()
    if online:
        raws = []
        for fn in (recpdcl_schemes, pfccl_schemes):
            try:
                got = fn(cache)
                raws += got
                log("ok  tracker %-12s schemes=%d" % (fn.__name__, len(got)))
            except Exception as ex:
                log("ERR tracker %s %s" % (fn.__name__, ex))
        if raws:
            cache["raw"] = raws
    raws = cache.get("raw", [])
    awards = [i for i in items.values() if i["tab"] == "awards"]
    cards, seen = [], set()
    for raw in raws:
        try:
            c = build_card(raw, cache, awards) if online else build_card_offline(raw, cache, awards)
        except Exception as ex:
            log("   card failed:", raw.get("heading", "")[:60], ex)
            continue
        if c["id"] in seen:
            continue
        seen.add(c["id"])
        cards.append(c)
    order = {"open": 0, "extended": 1, "coming": 2, "closed": 3, "result": 4}
    live = sorted([c for c in cards if c["stage"] in ("open", "extended", "coming")],
                  key=lambda c: (c.get("deadline") or "9999", order[c["stage"]]))
    done = sorted([c for c in cards if c["stage"] not in ("open", "extended", "coming")],
                  key=lambda c: c.get("updated") or "", reverse=True)
    cards = live + done
    if online:
        radar.save_json(CACHE_PATH, cache)
    radar.save_json(OUT_PATH, {"generated": radar.iso(NOW), "cards": cards}, compact=True)
    log("tracker cards:", len(cards), {s: sum(1 for c in cards if c["stage"] == s) for s in order})


def build_card_offline(raw, cache, awards):
    # same as online, but PDFs only come from the cache (never fetched)
    return build_card(raw, _OfflineCache(cache), awards)


class _OfflineCache(dict):
    def __init__(self, cache):
        super().__init__(cache)
        self["pdf"] = _NoFetch(cache["pdf"])


class _NoFetch(dict):
    def __init__(self, d):
        super().__init__(d)

    def __contains__(self, k):
        return True

    def __getitem__(self, k):
        return dict.get(self, k, "")
