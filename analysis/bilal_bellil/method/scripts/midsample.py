ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
"""midsample.py -> mid_units.json + mid_print.txt. Point sample (seed 2027) of the speech left after removing
known-empty and topic segments: 200 time points drawn uniformly over that speech time; each point's segment is judged.
RULE (fixed before reading): EMPTY if most of the segment is a song/jingle/lyrics, show framing (welcome, episode
number, schedule, goodbye), audience housekeeping (chat/username shout-outs, subscribe/like/follow, tickets, sponsor,
donation thanks), a tech or waiting moment (mic check, 'can you hear me', waiting for a caller), or model garbage.
TALK otherwise, including caller greetings inside a call, banter, and dull talk. Doubtful -> TALK."""
import bisect, csv, json, random, re, sqlite3
R = ROOT + ""
vids = set(open(R + "data/exports/bilal_bellil/video_ids.txt").read().split())
E = {int(r["segment_id"]) for r in csv.DictReader(open(R + "data/exports/bilal_bellil/empty_segments.csv", encoding="utf-8-sig"))}
T = set()
for n in ("sex_talk", "girls_talk"):
    for r in csv.DictReader(open(R + f"data/exports/windows/{n}_verdicts.csv", encoding="utf-8-sig")):
        if r["verdict"] == "yes": T |= {int(x) for x in re.findall(r"\d+", r["segment_ids"])}
segs = [(sid, e - s, t) for sid, v, s, e, t in sqlite3.connect(R + "data/darija.sqlite").execute(
    "select segment_id,video_id,start_seconds,end_seconds,text from transcript_segments where trim(text)<>'' order by segment_id")
    if v in vids and sid not in E and sid not in T]
cum, tot = [], 0.0
for _, d, _ in segs: tot += d; cum.append(tot)
rng = random.Random(2027)
pick = [segs[bisect.bisect_left(cum, rng.uniform(0, tot))] for _ in range(200)]
json.dump({"frame_sec": tot, "ids": [p[0] for p in pick]}, open("mid_units.json", "w"))
with open("mid_print.txt", "w", encoding="utf-8") as f:
    for i, (sid, d, t) in enumerate(pick): f.write(f"{i} {sid} {d:.0f}s {t[:170]}\n")
print(round(tot / 60, 1), "frame minutes")
