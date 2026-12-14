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
MDY_RX = re.compile(r"(Jan\w*|Feb\w*|Mar\w*|Apr\w*|May|Jun\w*|Jul\w*|Aug\w*|Sep\w*|Oct\w*|Nov\w*|Dec\w*)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DEADLINE_KEY = re.compile(r"(extended|last date|due date|bid submission|submission of (the )?(rfp|bids?|response)|rfp bid|bid due|"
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
    tried = cache.setdefault("ocr_tried", [])
    if url in c and (c[url] or url in tried or not url.lower().endswith(".pdf") or radar.OCR_BUDGET[0] <= 0):
        return c[url]
    try:
        from pypdf import PdfReader
        r = radar.S.get(url, timeout=60, stream=True)
        r.raise_for_status()
        data = r.raw.read(8_000_000, decode_content=True)
        reader = PdfReader(io.BytesIO(data))
        text = " ".join((reader.pages[i].extract_text() or "") for i in range(min(max_pages, len(reader.pages))))
        if len(text.strip()) < 100 and url not in tried:  # a scanned notice: read it with OCR
            tried.append(url)
            ocr = radar.ocr_pdf(data, pages=2)
            if ocr.strip():
                log("   ocr read:", url[-70:], len(ocr), "chars")
                text = ocr
        text = re.sub(r"\s+", " ", text)[:20000]
    except Exception as ex:
        log("   pdf read failed:", url[-80:], type(ex).__name__, str(ex)[:80])
        text = ""
    c[url] = text
    time.sleep(0.5)
    return text


def dates_in(window):
    out = []
    for dm in DATE_RX.finditer(window):
        d = parse_date(dm.group(0))
        if d:
            out.append(d)
    for dm in MDY_RX.finditer(window):
        try:
            out.append(dt.datetime(int(dm.group(3)), MONTHS[dm.group(1)[:3].lower()], int(dm.group(2)), 17, tzinfo=IST))
        except (ValueError, KeyError):
            pass
    return out


def deadline_from(text):
    """Latest date mentioned soon after a 'due date / bid submission / extended' phrase (covers 'extended from X to Y')."""
    best = None
    for m in DEADLINE_KEY.finditer(text):
        for d in dates_in(text[m.end(): m.end() + 260]):
            if dt.datetime(2015, 1, 1, tzinfo=IST) < d < NOW + dt.timedelta(days=400) and (best is None or d > best):
                best = d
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
                    if re.search(r"\.pdf$", href, re.I) and label and not re.search(
                            r"annual (report|return)|\bAGM\b|\bCSR\b|policy|financial statement|code of conduct|vigilance|RTI", label, re.I):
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
    docs = sorted([d for d in raw["docs"] if not JUNK_DOC.search(d["label"])], key=lambda d: d.get("date") or "")
    labels = " | ".join(d["label"] for d in docs) + " | " + heading
    stage = "open"
    for st, rx_ in STAGE_RULES:
        if rx_.search(labels):
            stage = st
            break
    if STAGE_RULES[4][1].search(heading) and stage != "result":
        stage = "coming"  # survey / consultant notice: the scheme itself has not been bid yet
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
    if deadline and deadline > NOW:  # a live deadline beats older result/qualification documents on the same page
        stage = "extended" if re.search(r"extension|extended", labels, re.I) else "open"
    elif stage in ("open", "extended") and deadline and deadline < NOW:
        stage = "closed"
    if stage in ("open", "extended") and deadline is None and last and last < NOW - dt.timedelta(days=75):
        stage = "closed"  # nothing new for 75 days and no readable deadline: assume bidding is over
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
    win = None
    if res and card["stage"] == "result":
        card["result_doc"] = {"label": res[-1]["label"], "url": res[-1]["url"]}
        if res[-1]["url"].lower().endswith(".pdf"):
            comps = rules.match_companies(pdf_text(res[-1]["url"], cache), COMPILED)
            comps = [c for c in comps if c not in ("pfccl", "recpdcl", "ctuil", "cea", "cerc")]
            if comps:
                win = {"companies": comps[:3], "title": res[-1]["label"], "url": res[-1]["url"], "item": None}
    win = win or match_award(name, award_items)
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


SCHEME_RE = re.compile(r"\bkV\b|transmission|substation|\bS/s\b|\bGSS\b|evacuation|\bline|\bREZ\b|condenser|STATCOM|"
                       r"pooling|corridor|grid|augmentation|\bbays?\b|\bICT", re.I)
RANK = {"coming": 0, "open": 1, "extended": 2, "closed": 3, "result": 4}


def merge_cards(a, b):
    """Same scheme listed twice (e.g. survey notice and RFP): keep the most advanced stage and all documents."""
    live = lambda c: c.get("deadline") and radar.parse_iso(c["deadline"]) > NOW
    if live(a) and not live(b):
        better = False
    elif live(b) and not live(a):
        better = True
    else:
        better = RANK.get(b["stage"], 0) > RANK.get(a["stage"], 0)
    if better:
        if live(b):
            a.pop("winner", None)
            a.pop("result_doc", None)
        for k in ("stage", "deadline", "deadline_doc", "page", "winner", "result_doc"):
            if b.get(k):
                a[k] = b[k]
    urls = {d["url"] for d in a["docs"]}
    a["docs"] = sorted(a["docs"] + [d for d in b["docs"] if d["url"] not in urls], key=lambda d: d.get("date") or "")[-14:]
    for k in ("updated",):
        if (b.get(k) or "") > (a.get(k) or ""):
            a[k] = b[k]
    for k in ("est_cost_cr", "len", "rfp_date"):
        a[k] = a.get(k) or b.get(k)


COMPILED = []
JUNK_DOC = re.compile(r"annual (report|return)|\bAGM\b|\bCSR\b|policy|financial statement|code of conduct|vigilance|\bRTI\b", re.I)


def run(items, online=True):
    cdoc = radar.load_json(os.path.join(radar.ROOT, "config", "companies.json"), {})
    COMPILED[:] = rules.compile_companies(cdoc["companies"])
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
    cards, seen = [], {}
    for raw in raws:
        try:
            c = build_card(raw, cache, awards) if online else build_card_offline(raw, cache, awards)
        except Exception as ex:
            log("   card failed:", raw.get("heading", "")[:60], ex)
            continue
        if not SCHEME_RE.search(c["name"]) or re.search(r"smart (prepaid )?meter|\bAMI\b|\bDPR\b|empanelment|outcome review|"
                                                         r"third.party|selection of agency|LiDAR", c["name"], re.I):
            continue  # not a transmission scheme (e.g. 'Limited to listed bidders', metering, DPR consultancy)
        key = re.sub(r"[^a-z0-9]+", " ", c["name"].lower()).strip()[:70]
        if key in seen:
            merge_cards(seen[key], c)
            continue
        seen[key] = c
        cards.append(c)
    add_nct(cards, items)
    link_related(cards, items)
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


NOT_PLACE = set(("supply installation construction balance dynamic compensation requirement region northern southern eastern "
                 "western north south east west green hydrogen ammonia projects project proposed network removal constraints "
                 "data centre center area district providing ultra high capacity corridor interconnection thermal plants plant "
                 "coming through renewable energy zone solar wind bird diverters transmission system scheme power phase part "
                 "evacuation establishment augmentation expansion substation strengthening integration new along "
                 "synchronous condenser condensers grid line lines pooling station stations interstate intrastate state "
                 "creation implementation upgradation reconductoring tbcb ists rtm bulk package nhpc ntpc powergrid sez "
                 "dist district establishing gas insulated rural urban sector nagar stage additional common development "
                 "taluk village complex park dam hep tps upgrading package qualification status result results notice "
                 "connectivity grant under with associated various works balance bus icts ict section transformation substations "
                 "loads load authority consortium electricity framework lead participation partner partners provider selection "
                 "service services basis design engineering key quarters residential staff tower towers turn manufacture "
                 "testing delivery fire protection buffer wall capacity extension agency survey consultant consultancy "
                 "detailed route alignment report bid bidding bidder bidders tariff based competitive process limited "
                 "company corporation private public spv letter intent award contract supply erection commissioning").split())


def place_words(name):
    """Capitalised words in a scheme name that are not generic or state names: usually the places it connects."""
    states = {w.lower() for st in rules.STATES for w in st.split()}
    return {w.lower() for w in re.findall(r"\b[A-Z][A-Za-z]{2,}", name)
            if w.lower() not in NOT_PLACE and w.lower() not in states and w.lower() not in STOPW and not w.isupper()}


OWN_SOURCES = {"recpdcl-tenders", "pfccl-tenders"}  # the card already lists these documents


def link_related(cards, items):
    """Attach news, awards and policy items about the same scheme to each card (shared place/scheme words),
    and borrow an estimated cost from an approval/policy item when the bid documents do not give one."""
    pool = [(set(re.findall(r"[a-z]{3,}", it["title"].lower())), it) for it in items.values() if it["source"] not in OWN_SOURCES]
    df = {}
    for toks, _ in pool:
        for w in toks:
            df[w] = df.get(w, 0) + 1
    for c in cards:
        want = place_words(c["name"]) & {w for w in df if df[w] <= 15}  # place names that pick out this scheme
        if not want:
            continue
        need = 1  # one rare place name is enough when the item is about grid work (checked below)
        hits = []
        for toks, it in pool:
            common = want & toks
            single_ok = need == 1 and df[next(iter(common), "")] <= 3 if common else False
            if (len(common) >= 2 or single_ok) and len(next(iter(common))) >= 4 and \
                    re.search(r"transmission|sub-?station|\bline|scheme|evacuat|kV|GW|MW|REZ|LoI|grid", it["title"], re.I):
                hits.append((len(common), it.get("published") or it["first_seen"], it))
        hits.sort(key=lambda h: (h[0], h[1]), reverse=True)
        rel = [h[2] for h in hits[:6]]
        if rel:
            c["related"] = [{"title": it["title"], "url": it["url"], "tab": it["tab"],
                             "date": (it.get("published") or it["first_seen"])[:10], "value_cr": it.get("value_cr")}
                            for it in rel]
        if not c.get("est_cost_cr"):
            cost = next((it for it in rel if it["tab"] in ("policy", "news", "awards") and it.get("value_cr")
                         and re.search(r"approv|clear|cost|worth|crore", it["title"], re.I)
                         and not re.search(r"order|wins|bags|secures", it["title"], re.I)), None)
            if cost:
                c["est_cost_cr"], c["est_cost_src"] = cost["value_cr"], {"title": cost["title"], "url": cost["url"]}


def same_scheme(a, b):
    na, nb = set(re.findall(r"\d+(?:\.\d+)?", a)), set(re.findall(r"\d+(?:\.\d+)?", b))
    pa_, pb_ = set(re.findall(r"part[\s\-:]*([a-z0-9]{1,3})\b", a.lower())), set(re.findall(r"part[\s\-:]*([a-z0-9]{1,3})\b", b.lower()))
    if (na and nb and na != nb) or (pa_ and pb_ and pa_ != pb_):
        return False  # Part-5 vs Part-6, 6 GW vs 4 GW: different schemes
    ta, tb = key_tokens(a), key_tokens(b)
    if ta and tb and len(ta & tb) / len(ta | tb) >= 0.5:
        return True
    pa, pb = place_words(a), place_words(b)
    return len(pa & pb) >= 2


def add_nct(cards, items):
    """Schemes approved by NCT / MoP (from CTUIL's letters): give matching cards their official estimated cost,
    and add TBCB schemes that no bid coordinator has put out yet as 'Coming up' cards."""
    nct = sorted((it for it in items.values() if it.get("nct")), key=lambda it: it.get("published") or "", reverse=True)
    for it in nct:
        r = it["nct"]
        match = next((c for c in cards if same_scheme(c["name"], r["name"])), None)
        src = {"title": "NCT approval: " + it["title"].replace("NCT approves ", "")[:160], "url": it["url"]}
        if match:
            if not match.get("est_cost_cr") or match.get("est_cost_src", {}).get("title", "").startswith("NCT") is False:
                match["est_cost_cr"], match["est_cost_src"] = r["cost_cr"], src
            match.setdefault("approved", (it.get("published") or "")[:10] or None)
            continue
        if r["mode"] != "TBCB":
            continue
        text = r["name"]
        cards.append({
            "id": hashlib.sha1(("nct" + r["name"].lower()).encode()).hexdigest()[:12],
            "name": r["name"], "agency": r.get("agency") or "BPC to be named", "route": "TBCB", "scope": "ISTS",
            "stage": "coming", "deadline": None, "deadline_doc": None, "rfp_date": None,
            "updated": it.get("published"), "approved": (it.get("published") or "")[:10] or None,
            "page": it["url"].split("#")[0], "kv": rules.voltages(text), "cap": rules.capacities(text),
            "len": rules.length_km(text), "est_cost_cr": r["cost_cr"], "est_cost_src": src,
            "states": [s for s, rx_ in rules.STATE_RES if rx_.search(text)],
            "docs": [{"label": "NCT / MoP approval letter", "url": it["url"].split("#")[0], "date": it.get("published")}],
        })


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
