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
                  r"interim order|order dated|purchase order for shares)\b|\b(gold|silver|excellence|best|recognition|honou?r|CSR)\b.*\bawards?\b|\bawards? (at|for)\b|ICQCC")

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
              r"cessation|KMP|allotment of (securities|shares|equity)|ESG rating|confirmation of redemption|payment of interest|record date|loss of share|analysts?/institutional investor meet|change in registered office|issue of duplicate|SEBI \(LODR\) .*Regulation 7\(3\)|annual secretarial compliance")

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
                r"Kuwait|Bangladesh|Nepal|Sri Lanka|Philippines|Vietnam|Indonesia|Malaysia|Africa|Europe|Middle East)\b")
INDIA_RE = rx(r"\bIndia|Indian\b|crore|₹|\bRs\.?\s|" + "|".join(STATES))
