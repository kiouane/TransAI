ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
"""sample.py -> sample_units.json + sample_print.txt. Stratified random sample (seed 2026) of speech not yet counted.
B = girl/dating context windows (girls_ctx.jsonl), C = 4-segment blocks of all other speech. Segments in A (counted) are excluded."""
import csv, json, random, sqlite3
D = ROOT + "data/exports/windows/"
vids = set(open(ROOT + "data/exports/bilal_bellil/video_ids.txt").read().split())
A = set()
for n in ("sex_talk", "girls_talk"):
    for r in csv.DictReader(open(D + n + "_verdicts.csv", encoding="utf-8-sig")):
        if r["verdict"] == "yes": A |= {int(x) for x in r["segment_ids"].split()}
c = sqlite3.connect(ROOT + "data/darija.sqlite")
seg = {sid: (v, e - s, t) for sid, v, s, e, t in c.execute(
    "select segment_id,video_id,start_seconds,end_seconds,text from transcript_segments where trim(text)<>'' order by video_id,start_seconds") if v in vids}
order = list(seg)                      # sorted by video, time
wins = [json.loads(l) for l in open(D + "girls_ctx.jsonl", encoding="utf-8")]
Bseg = {s for w in wins for s in w["segment_ids"] if s in seg} - A
Cseg = [s for s in order if s not in A and s not in Bseg]
rng = random.Random(2026)
units = []
for w in rng.sample(wins, 120):
    ids = [s for s in w["segment_ids"] if s in Bseg]
    if ids: units.append({"unit": "B:" + w["window_id"], "stratum": "B", "video": w["video_id"], "ids": ids})
pos = {s: i for i, s in enumerate(order)}
for s0 in rng.sample(Cseg, 60):
    i = pos[s0]; ids = [s for s in order[i:i + 4] if s in set(Cseg) and seg[s][0] == seg[s0][0]]
    units.append({"unit": f"C:{s0}", "stratum": "C", "video": seg[s0][0], "ids": ids})
tot = {"A": sum(seg[s][1] for s in A if s in seg), "B": sum(seg[s][1] for s in Bseg), "C": sum(seg[s][1] for s in Cseg)}
json.dump({"totals_sec": tot, "units": units}, open("sample_units.json", "w", encoding="utf-8"))
with open("sample_print.txt", "w", encoding="utf-8") as f:
    for u in units:
        f.write(f"=== {u['unit']}\n")
        i = pos[u["ids"][0]]
        if i and seg[order[i-1]][0] == u["video"]: f.write(f".{order[i-1]} {seg[order[i-1]][2][-250:]}\n")
        for s in u["ids"]: f.write(f" {s} {seg[s][2]}\n")
print({k: round(v / 60, 1) for k, v in tot.items()}, len(units), "units")
