# Grid Radar

A free, self-updating tracker of India's power transmission sector: new tenders, contract awards, company filings,
policy and planning, and news, for owners, EPC contractors and equipment makers (transformers, conductors, towers).

**How it works (₹0 to run)**
- Every hour a GitHub Actions job runs `scripts/radar.py`.
- It reads the sources in `config/sources.json` (TBCB agency pages, CTUIL, CEA, CERC, Ministry of Power, BSE/NSE filings, Google News searches, trade press).
- Fixed keyword rules in `scripts/rules.py` decide the tab and the tags (company, voltage, ISTS/State, TBCB/RTM, topic, ₹ value). No AI, so every tag can be traced to a word in the item.
- Every item is kept forever in `data/archive/YYYY-MM.json` with the date it was published and the date it was first seen.
- The website in `site/` is plain HTML/JS, published on GitHub Pages.

**Editing**
- Add or remove companies: `config/companies.json` (aliases are matched as whole words).
- Add a source: `config/sources.json` (types: `gnews`, `rss`, `page`, `bse`, `nse_rss`).
- Change sorting/tag rules: `scripts/rules.py`.
- Manual refresh: Actions tab → "Hourly update" → Run workflow.

**Keyboard**: `1`–`8` tabs (1 = Tracker), `/` search, `J`/`K` move, `O` open, `E` details, `B` save, `C` company page, `F` filter panel, `X` clear, `N` new only, `S` source status, `T` theme, `?` help.
