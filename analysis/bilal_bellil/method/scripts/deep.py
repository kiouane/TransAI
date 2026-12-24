ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
"""deep.py EP [EP...] [-c CHARS]: print unread context-word windows (girls_ctx) of the given episodes:
windows not in the random sample, showing their uncounted hit segments (+ = neighbour already counted)."""
import csv, json, re, sys, sqlite3
X = ROOT + "data/exports/"
args = sys.argv[1:]; ch = 220
if "-c" in args: i = args.index("-c"); ch = int(args[i + 1]); args = args[:i] + args[i + 2:]
ep2v = {e["episode"]: e["video_id"] for e in csv.DictReader(open(X + "bilal_bellil/episodes.csv", encoding="utf-8-sig"))}
A = set()
for n in ("sex_talk", "girls_talk", "deep"):
    try:
        for r in csv.DictReader(open(X + f"windows/{n}_verdicts.csv", encoding="utf-8-sig")):
            if r["verdict"] == "yes": A |= {int(x) for x in re.findall(r"\d+", r["segment_ids"])}
    except FileNotFoundError: pass
S = json.load(open("sample_units.json")); samp = {u["unit"][2:] for u in S["units"] if u["stratum"] == "B"}
txt = dict(sqlite3.connect(ROOT + "data/darija.sqlite").execute("select segment_id,text from transcript_segments"))
for l in open(X + "windows/girls_ctx.jsonl", encoding="utf-8"):
    w = json.loads(l)
    if w["video_id"] not in {ep2v[e] for e in args} or w["window_id"] in samp: continue
    hits = [s for s in w["hit_segment_ids"] if s not in A]
    if not hits: continue
    terms = sorted({m.get("term", str(m)) if isinstance(m, dict) else str(m) for m in w["matches"]})[:6]
    print(f"== {w['window_id']} [{', '.join(terms)}]")
    for s in hits:
        near = "+" if (s - 1 in A or s + 1 in A) else " "
        print(f"{near}{s} {txt[s][:ch]}")
