ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
"""empty.py -> data/exports/bilal_bellil/empty_segments.csv: segments that are not real talk.
Kinds: intro / outro / framing (mid-intro or outro blocks from edge_marks.csv, marked by reading),
flagged (pipeline hallucination flags), invented_phrase (the model's recurring 'today we'll talk about an important topic' line)."""
import csv, re, sqlite3
R = ROOT + ""
eps = {e["episode"]: e["video_id"] for e in csv.DictReader(open(R + "data/exports/bilal_bellil/episodes.csv", encoding="utf-8-sig"))}
c = sqlite3.connect(R + "data/darija.sqlite")
TOPIC = set()  # a segment judged as topic talk is real talk by definition: never empty
for n in ("sex_talk", "girls_talk", "deep"):
    for r in csv.DictReader(open(R + f"data/exports/windows/{n}_verdicts.csv", encoding="utf-8-sig")):
        if r["verdict"] == "yes": TOPIC |= {int(x) for x in re.findall(r"\d+", r["segment_ids"])}
PHRASE = re.compile(r"اليوم غادي نهضرو على واحد الموضوع اللي هو مهم بزاف")
out = {}
for m in csv.DictReader(open("edge_marks.csv", encoding="utf-8")):
    vid = eps[m["episode"]]
    rows = c.execute("select segment_id,start_seconds,flags,text from transcript_segments where video_id=? and trim(text)<>'' order by start_seconds", (vid,)).fetchall()
    pos = {r[0]: i for i, r in enumerate(rows)}
    if m["intro_last"]:
        for r in rows[:pos[int(m["intro_last"])] + 1]: out[r[0]] = (vid, "intro")
    if m["outro_first"]:
        for r in rows[pos[int(m["outro_first"])]:]: out[r[0]] = (vid, "outro")
    for rng in filter(None, m["extra"].split(";")):
        a, b = (rng.split("-") + [rng])[:2]
        for r in rows[pos[int(a)]:pos[int(b)] + 1]: out.setdefault(r[0], (vid, "framing"))
    for sid, _, flags, text in rows:
        if sid in out: continue
        if flags: out[sid] = (vid, "flagged")
        elif PHRASE.search(text): out[sid] = (vid, "invented_phrase")
out = {k: v for k, v in out.items() if k not in TOPIC}
assert len(set(eps.values())) == 99 and not (set(out) & TOPIC)
with open(R + "data/exports/bilal_bellil/empty_segments.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f); w.writerow(["segment_id", "video_id", "kind"])
    for sid in sorted(out): w.writerow([sid, *out[sid]])
print(len(out), "empty segments")
