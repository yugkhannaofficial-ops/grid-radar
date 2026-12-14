"""Tagging and sorting rules. Plain keyword rules, no AI: every tag can be traced to a word in the item."""
import re

def rx(pattern):
    return re.compile(pattern, re.I)

# Is this item about the power grid at all?
GRID_RE = rx(r"\btransmission\b|\bsubstations?\b|\btransformers?\b|\breactors?\b|\bHVDC\b|\b\d{3}\s?kV\b|\bkV\b|"
             r"\bpower grid\b|\bPOWERGRID\b|\bTBCB\b|\bISTS\b|\bGIS\b|\bSTATCOM\b|\bconductors?\b|\btowers?\b.*\b(line|transmission)\b|"
             r"\bpooling station\b|\bevacuat\w*|\bgrid\b|\bswitchgear\b|\bMVA\b|\bCTUIL\b|\bNCT\b|\bT&D\b")

AWARD_RE = rx(r"\b(order|orders|contract|contracts|LoI|LoA|letter of (award|intent)|wins?|won|bags?|bagged|secures?|secured|"
              r"awarded|allotted|allocated|bagging|receipt of (order|contract)|emerges? (as )?(the )?(successful|lowest)|lowest bidder|L-?1 bidder|"
              r"successful bidder|acquires? .*SPV|SPV .*(transfer|acquisition)|order inflow|order book)\b")
# words that look like awards but are not (court/regulator orders etc.)
NOT_AWARD_RE = rx(r"\b(CERC order|tariff order|court|tribunal|APTEL|SEBI order|penalty|GST order|tax demand|show cause|"
                  r"interim order|order dated|purchase order for shares|NCLT|NCLAT|appeal|hearing|orders? passed|actions? taken|"
                  r"order ?book|order inflow|order intake|order pipeline|order backlog|outstanding orders|confident of winning|"
                  r"merit order|loans?|ECB|QIP|bonds?|valuation|profit|results?|Q[1-4] ?FY\d\d|share price)\b|\b(gold|silver|excellence|best|recognition|honou?r|CSR)\b.*\bawards?\b|\bawards? (at|for)\b|ICQCC")

TENDER_RE = rx(r"\b(tenders?|RFP|RfQ|NIT|bids? invited|invites? bids|bidding|EOI|expression of interest|"
               r"request for (proposal|qualification)|bid (submission|due date|deadline))\b")

POLICY_RE = rx(r"\b(National Committee on Transmission|NCT|Central Electricity Authority|\bCEA\b|CERC|Ministry of Power|"
               r"National Electricity Plan|transmission plan|GNA|regulations?|guidelines?|policy|amendment|notification|"
               r"approves?|approval|cabinet)\b")

# routine exchange filings that are not useful
NOISE_RE = rx(r"trading window|newspaper (publication|advertisement)|loss of share certificate|duplicate share|"
              r"regulation 74\s*\(5\)|reg\.? 74\(5\)|compliance certificate|ESOP|ESOS|employee stock|"
              r"investor complaints|shareholding pattern|certificate under reg|book closure|record date|"
              r"change in (directorate|director)|resignation of|appointment of (company secretary|secretarial auditor)|"
              r"postal ballot|scrutinizer|e-voting|transcript of|audio recording|intimation of (analyst|investor) meet|"
              r"schedule of analyst|copy of newspaper|statement of deviation|related party transactions disclosure|"
              r"cessation|KMP|allotment of (securities|shares|equity)|ESG rating|confirmation of redemption|payment of interest|record date|loss of share|analysts?/institutional investor meet|change in registered office|issue of duplicate|SEBI \(LODR\) .*Regulation 7\(3\)|annual secretarial compliance|schedule of meet|allotment of [0-9,]+ (equity )?shares|unpublished price sensitive|closure of trading|loss of certificate|reg\.? 39\s*\(3\)|regulation 39\s*\(3\)")

RESULTS_RE = rx(r"financial results|quarterly results|results for the quarter|outcome of board meeting|investor presentation|"
                r"earnings call|conference call|credit rating|rating action|annual report")

TOPICS = [
    ("Transformer", rx(r"\btransformers?\b|\bICTs?\b|\binter-?connecting transformer|\bMVA\b")),
    ("Reactor", rx(r"\breactors?\b")),
    ("HVDC", rx(r"\bHVDC\b|±\s?\d{3}\s?kV")),
    ("Substation", rx(r"\bsubstations?\b|\bsub-station|\bGSS\b|\bGIS\b|\bAIS\b|\bpooling station")),
    ("Line", rx(r"\btransmission lines?\b|\bD/C\b|\bS/C\b|\bckm\b|\bline\b.*\bkV\b|\bkV\b.*\bline\b")),
    ("Conductor/Cable", rx(r"\bconductors?\b|\bHTLS\b|\bACSR\b|\bcables?\b")),
    ("Tower", rx(r"\btowers?\b|\blattice\b|\bmonopole")),
    ("STATCOM/Condenser", rx(r"\bSTATCOM\b|synchronous condenser|\bSVC\b")),
    ("Switchgear", rx(r"\bswitchgear\b|\bbreakers?\b")),
    ("Renewable evacuation", rx(r"\bevacuat\w*|\bREZ\b|renewable energy zone|green energy corridor")),
    ("Results", RESULTS_RE),
]

ROUTE_TAGS = [
    ("TBCB", rx(r"\bTBCB\b|tariff[- ]based competitive bidding|\bPFCCL\b|\bRECPDCL\b|PFC Consulting|REC Power Development")),
    ("RTM", rx(r"\bRTM\b|regulated tariff mechanism")),
]

ISTS_RE = rx(r"\binter-?state\b|\bISTS\b|\bCTUIL\b|\bCTU\b|\binter-?regional\b|National Committee on Transmission|\bNCT\b")
STATE_RE = rx(r"\bintra-?state\b|\bSTU\b|state transmission utility")

STATES = ["Rajasthan", "Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka", "Uttar Pradesh", "Andhra Pradesh", "Telangana",
          "Madhya Pradesh", "Punjab", "Haryana", "West Bengal", "Odisha", "Bihar", "Kerala", "Jharkhand", "Chhattisgarh",
          "Assam", "Himachal Pradesh", "Uttarakhand", "Delhi", "Jammu", "Ladakh", "Goa"]
STATE_RES = [(s, rx(r"\b" + re.escape(s) + r"\b")) for s in STATES]

KV_RE = rx(r"(±\s?)?(\d{2,4})\s?/?\s?(?:\d{2,4}\s?)?kV")

VALUE_RE = rx(r"(?:Rs\.?|INR|₹)\s?([\d,]+(?:\.\d+)?)[\s-]*(crores?|cr\.?|lakhs?|billion|bn|million|mn)\b(?!\s*/)"
              r"|([\d,]+(?:\.\d+)?)[\s-]*(crores?|cr)\b(?!\s*/)")


def voltages(text):
    out = set()
    for m in KV_RE.finditer(text):
        v = int(m.group(2))
        if m.group(1):
            out.add("HVDC")
        if v >= 765:
            out.add("765 kV+")
        elif v >= 400:
            out.add("400 kV")
        elif v >= 220:
            out.add("220 kV")
        elif v >= 66:
            out.add("≤132 kV")
    if re.search(r"\bHVDC\b", text, re.I):
        out.add("HVDC")
    return sorted(out)


def value_crore(text):
    best = None
    for m in VALUE_RE.finditer(text):
        num, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        try:
            n = float(num.replace(",", ""))
        except ValueError:
            continue
        u = unit.lower().rstrip(".")
        if u in ("crore", "crores", "cr"):
            cr = n
        elif u in ("lakh", "lakhs"):
            cr = n / 100
        elif u in ("billion", "bn"):
            cr = n * 100
        elif u in ("million", "mn"):
            cr = n / 10
        else:
            continue
        if best is None or cr > best:
            best = cr
    return round(best, 2) if best else None


def compile_companies(companies):
    out = []
    for c in companies:
        # short all-caps aliases must match case exactly to avoid false hits
        strict = [a for a in c["aliases"] if len(a) <= 5 and a.isupper()]
        loose = [a for a in c["aliases"] if a not in strict]
        regs = []
        if loose:
            regs.append(re.compile("|".join(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])" for a in loose), re.I))
        if strict:
            regs.append(re.compile("|".join(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])" for a in strict)))
        excl = re.compile("|".join(re.escape(x) for x in c.get("exclude", [])), re.I) if c.get("exclude") else None
        out.append((c, regs, excl))
    return out


def match_companies(text, compiled):
    found = []
    for c, regs, excl in compiled:
        t = excl.sub(" ", text) if excl else text
        if any(r.search(t) for r in regs):
            found.append(c["id"])
    return found

# low-value news (stock tips, price chatter)
NEWS_NOISE_RE = rx(r"share price:|stocks? to buy|target price|buy or sell|multibagger|dividend history|stock picks?|"
                   r"technical(s)? view|stocks? in focus|stocks to watch|top gainers|top losers|penny stock")
FOREIGN_RE = re.compile(r"\b(Finland|Saudi|UAE|Abu Dhabi|Dubai|Germany|UK|United Kingdom|Britain|US|USA|United States|Australia|"
                r"Sweden|Norway|Denmark|Netherlands|Brazil|Canada|Mexico|Chile|Spain|Italy|France|Poland|Egypt|Oman|Qatar|"
                r"Kuwait|Bangladesh|Nepal|Sri Lanka|Nigeria|Nigerian|Greece|Greek|Ireland|Korea|Korean|Japan|China|Chinese|Turkey|Taiwan|Singapore|Thailand|Montreal|Texas|California|Katsina|Lagos|Kenya|Ghana|Zambia|Tanzania|Ethiopia|Uganda|Pakistan|Bhutan|Myanmar|Kazakhstan|Uzbekistan|Mongolia|Iraq|Jordan|Morocco|Senegal|Mozambique|Peru|Colombia|Argentina|Philippines|Vietnam|Indonesia|Malaysia|Africa|Europe|Middle East)\b")
INDIA_RE = rx(r"\bIndia|Indian\b|crore|₹|\bRs\.?\s|" + "|".join(STATES))


# ---------------------------------------------------------------- smart facts (value, capacity, length, kind)
NUM = r"(\d[\d,]*(?:\.\d+)?)"
MULT_RE = re.compile(NUM + r"\s*[x×X\*]\s*" + NUM + r"\s*(MVA|MVAr|MW|MWh|GW|GWh)\b")
CAP_RE = re.compile(NUM + r"\s*(MVA|MVAr|MW|MWh|GW|GWh)\b")
LEN_RE = re.compile(NUM + r"\s*(c?kms?|circuit[ -]km|kilomet(?:er|re)s?)\b", re.I)
APPROX_RE = rx(r"\b(over|more than|above|about|around|approx\.?|approximately|nearly|up ?to|upto|plus|worth over|in excess of)\s*"
               r"(?:Rs\.?|INR|₹)?\s*\d|\d[\d,.]*[\s-]*(crore|cr)[\s-]*plus")
ANNUAL_RE = rx(r"per (year|annum)|/\s?(year|yr|annum)\b|annual(ly)?\b|\bp\.a\.")


def _num(s):
    return float(s.replace(",", ""))


def capacities(text):
    """Largest capacity per unit family, as display strings like '630 MVA', '6 GW', '2,640 MWh'."""
    best = {}
    spans = []
    for m in MULT_RE.finditer(text):
        val = _num(m.group(1)) * _num(m.group(2))
        spans.append(m.span())
        best_add(best, val, m.group(3))
    for m in CAP_RE.finditer(text):
        if any(a <= m.start() < b for a, b in spans):
            continue
        best_add(best, _num(m.group(1)), m.group(2))
    out = []
    for fam in ("MVA", "MW", "MWh"):
        if fam in best:
            v = best[fam]
            if fam == "MW" and v >= 1000:
                out.append(fmt(v / 1000) + " GW")
            elif fam == "MWh" and v >= 10000:
                out.append(fmt(v / 1000) + " GWh")
            else:
                out.append(fmt(v) + " " + fam)
    return out


def best_add(best, val, unit):
    fam, mult = {"MVA": ("MVA", 1), "MVAr": ("MVA", 1), "MW": ("MW", 1), "GW": ("MW", 1000),
                 "MWh": ("MWh", 1), "GWh": ("MWh", 1000)}[unit]
    v = val * mult
    if 0 < v < 10_000_000 and v > best.get(fam, 0):
        best[fam] = v


def fmt(v):
    return ("{:,.1f}".format(v).rstrip("0").rstrip(".")) if v % 1 else "{:,.0f}".format(v)


def length_km(text):
    best = None
    for m in LEN_RE.finditer(text):
        v = _num(m.group(1))
        if 0 < v < 50000 and (best is None or v > best):
            best = v
    return fmt(best) + " km" if best else None


KINDS = [  # first match wins: one word that says what the item is about
    ("HVDC", rx(r"\bHVDC\b|±\s?\d{3}\s?kV")),
    ("Transformer", rx(r"\btransformers?\b|\bICTs?\b|\bMVA\b")),
    ("Reactor", rx(r"\breactors?\b|\bMVAr\b")),
    ("STATCOM", rx(r"\bSTATCOM\b|synchronous condenser|\bSVC\b")),
    ("Storage", rx(r"\bBESS\b|battery (energy )?storage|energy storage|pumped storage|\bPSP\b|\bMWh\b|\bGWh\b")),
    ("Substation", rx(r"\bsubstations?\b|\bsub-station|\bGSS\b|\bGIS\b|\bpooling station|\bS/s\b")),
    ("Line", rx(r"\btransmission lines?\b|\bD/C\b|\bckm\b|\bline\b")),
    ("Conductor", rx(r"\bconductors?\b|\bHTLS\b|\bACSR\b|\bOPGW\b")),
    ("Cable", rx(r"\bcables?\b|\bwires?\b")),
    ("Tower", rx(r"\btowers?\b|\bmonopoles?\b")),
    ("Switchgear", rx(r"\bswitchgear\b|\bbreakers?\b")),
    ("Metering", rx(r"smart met(er|ering)|\bAMI\b|prepaid met")),
    ("Solar", rx(r"\bsolar\b")),
    ("Wind", rx(r"\bwind\b")),
    ("Turnkey/EPC", rx(r"\bEPC\b|turnkey|engineering,? procurement")),
    ("Transmission", rx(r"\btransmission\b|\bTBCB\b|\bISTS\b|\bRTM\b|\bT&D\b")),
    ("Power plant", rx(r"\bthermal\b|\bhydro\b|\bnuclear\b|\bplants?\b|\bTPS\b|\bSTPP\b")),
    ("Results", rx(r"financial results|quarterly results|results for the quarter|\bQ[1-4]\s?FY|\bFY\d\d results|\b(net )?profit\b|"
                   r"\brevenue\b|earnings|\bEBITDA\b")),
    ("Deal", rx(r"\bpartners?\b|\bpartnership\b|\bJV\b|joint venture|\bMoU\b|\bacquir\w+|acquisition|stake")),
    ("Stock", rx(r"\bstocks?\b|\bshares? (rise|jump|fall|surge|gain|slip|rally)|\bRSI\b|target price|\brally\b")),
    ("Funding", rx(r"\b(QIP|NCDs?|bonds?|ECB|loan|fund ?rais\w*|debentures?|rights issue|InvIT)\b")),
    ("Rating", rx(r"credit rating|rating action|\bCRISIL\b|\bICRA\b|\bCARE Ratings\b")),
    ("Planning", rx(r"\bNCT\b|National Committee on Transmission|transmission plan|\bCEA\b|planning criteria")),
    ("Regulation", rx(r"\bCERC\b|\bAPTEL\b|regulations?|tariff order|petition")),
]


def kind_of(text, tab, title=None):
    for t in ([title] if title else []) + [text]:
        for name, r in KINDS:
            if r.search(t):
                return name
    return {"tenders": "Tender", "awards": "Order", "policy": "Policy", "filings": "Filing"}.get(tab, "Company")


USD_INR = 88  # rough rate for converting dollar figures; such values are always shown as approximate
USD_RE = rx(r"(?:US\s?\$|\$|USD\s?)\s?([\d,]+(?:\.\d+)?)\s*(billion|bn|million|mn|m)\b")


def smart_value(text):
    """(value in crore, approx?, annual?) for the main rupee figure; dollar figures converted roughly."""
    v = value_crore(text)
    if not v:
        m = USD_RE.search(text)
        if not m:
            return None, False, False
        n = float(m.group(1).replace(",", ""))
        usd = n * (1e9 if m.group(2).lower() in ("billion", "bn") else 1e6)
        return round(usd * USD_INR / 1e7), True, bool(ANNUAL_RE.search(text))
    approx = bool(APPROX_RE.search(text))
    annual = bool(ANNUAL_RE.search(text)) and not re.search(r"total (contract|order|project) value", text, re.I)
    return v, approx, annual


# ---------------------------------------------------------------- accuracy rules (2026-12-14)
# strong grid words: an item with one of these is clearly about the transmission grid
STRONG_GRID_RE = rx(r"\btransmission\b|\bsubstations?\b|\bsub-station|\btransformers?\b|\breactors?\b|\bHVDC\b|\b\d{2,4}\s?kV\b|"
                    r"\bT&D\b|\bTBCB\b|\bISTS\b|\bGIS\b|\bconductors?\b|\bpooling station|\bswitchgear\b|\bSTATCOM\b|"
                    r"\bpower grid\b|\bPOWERGRID\b|\bgrid (connectivity|strengthening|substation)|\btowers?\b.{0,30}\b(line|transmission)|"
                    r"\bMVA\b|\bOPGW\b|\bHTLS\b|\bevacuation\b|\bBESS\b|battery energy storage|energy storage|pumped storage")
# business that is clearly not grid (orders for these go to News, not Awards)
NON_GRID_RE = rx(r"\bturbines?\b|\bboilers?\b|thermal power (plant|station|project)|\bTPS\b|\bSTPP\b|\bnuclear\b|\bhydro ?power\b|"
                 r"\brailways?\b|\bmetro\b|\bdefen[cs]e\b|\bnaval\b|\bwater (supply|treatment|pipeline)|\birrigation\b|"
                 r"\bbuildings?\b|\breal estate\b|\bresidential\b|\bhospital\b|\bairport\b|\bhighways?\b|\broads?\b|\bbridges?\b|"
                 r"\bdata cent(er|re)s?\b|\boil (and|&) gas\b|\brefinery\b|\bpetrochem\w*|\bsteel plant\b|\bcement\b|\bmining\b|"
                 r"\bgas turbine|\bgenerators? sets?|\btunnel|\bsemiconductor|\bEV charging\b")
# tender-page notices that are not grid tenders
NOT_TENDER_RE = rx(r"retainer|advanced metering|smart prepaid metering|AMI service provider|consulting agency|consultant for providing support|empanelment|recruitment|hiring|vacanc|"
                   r"internship|advertisement for|auction of scrap|disposal of|house ?keeping|security services|canteen|"
                   r"annual maintenance contract for (computers|printers|AC)|outcome review|third.party (evaluation|monitoring)")
