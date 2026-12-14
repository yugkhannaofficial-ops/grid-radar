import sys, json; sys.path.insert(0, "scripts")
import radar, rules
cfg = json.load(open("config/sources.json")); comp = json.load(open("config/companies.json"))["companies"]
by_id = {c["id"]: c for c in comp}; cc = rules.compile_companies(comp)
src = {x["id"]: x for x in cfg["sources"]}
t = radar.fetch_powergrid_tenders(src["pg-tenders"])
print("## tenders", len(t))
for r in t: 
    it = radar.tag(r, src["pg-tenders"], cc, by_id); print("  ", it and it["tab"], it and it.get("value_cr"), r["published"], "|", r["title"][:110], "|", r["summary"][:120])
st = {}
a = radar.fetch_powergrid_awards(dict(src["pg-awards"], per_run=12), st)
print("## awards", len(a), "seen", len(st["pg_aoc_seen"]))
for r in a:
    it = radar.tag(r, src["pg-awards"], cc, by_id); print("  ", it and it["tab"], it and it.get("value_cr"), it and it["companies"], r["published"], "|", r["title"][:120]); print("      ", r["summary"][:300])
