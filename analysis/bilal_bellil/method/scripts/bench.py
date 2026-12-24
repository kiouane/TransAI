"""Per-episode stats + v2 sex-talk share for the 99 Bilal Bellil episodes.
Writes episode_stats.csv and sex_talk_by_episode.csv (v2) next to episodes.csv."""
import csv, re, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # repo root
EXP = ROOT / "data/exports/bilal_bellil"
import os
VERDS = [ROOT / f"data/exports/windows/{n}_verdicts.csv" for n in os.environ.get("LISTS", "sex_talk").split(",")]
OUT = os.environ.get("OUT", "sex_talk_by_episode.csv")

eps = list(csv.DictReader(open(EXP / "episodes.csv", encoding="utf-8-sig")))
vid2ep = {e["video_id"]: e for e in eps}

yes_ids, har_ids = set(), set()
for r in (r for v in VERDS for r in csv.DictReader(open(v, encoding="utf-8-sig"))):
    if r["verdict"] != "yes":
        continue
    ids = {int(x) for x in re.findall(r"\d+", r["segment_ids"])}
    (har_ids if r["note"].startswith("harassment") else yes_ids).update(ids)
har_only = har_ids - yes_ids          # a segment also in a non-harassment story counts as non-harassment
topic = yes_ids | har_ids

# segments that are not real talk (intro/outro/framing/model garbage); topic segments are never in it
EMPTY = {int(r["segment_id"]) for r in csv.DictReader(open(EXP / "empty_segments.csv", encoding="utf-8-sig"))}
assert not (EMPTY & topic)
conn = sqlite3.connect(ROOT / "data/darija.sqlite")
st = {v: dict(words=0, segs=0, speech=0.0, empty=0.0, nontalk=0.0, topic=0.0, har=0.0) for v in vid2ep}
for sid, vid, s, e, text in conn.execute(
        "SELECT segment_id, video_id, start_seconds, end_seconds, text FROM transcript_segments"):
    if vid not in st:
        continue
    d, t = e - s, (text or "").strip()
    x = st[vid]
    if not t:
        x["empty"] += d
        continue
    x["segs"] += 1
    x["words"] += len(t.split())
    x["speech"] += d
    if sid in EMPTY:
        x["nontalk"] += d
    if sid in topic:
        x["topic"] += d
    if sid in har_only:
        x["har"] += d

m = lambda sec: round(sec / 60, 2)
with open(EXP / "episode_stats.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["episode", "video_id", "title", "duration_minutes", "speech_minutes", "empty_segment_minutes",
                "non_speech_minutes", "speech_ratio", "segments", "words", "words_per_speech_minute"])
    for e in eps:
        x, dur = st[e["video_id"]], float(e["duration_seconds"] or 0)
        w.writerow([e["episode"], e["video_id"], e["title"], m(dur), m(x["speech"]), m(x["empty"]),
                    m(dur - x["speech"]), round(x["speech"] / dur, 4) if dur else "",
                    x["segs"], x["words"], round(x["words"] / (x["speech"] / 60), 1) if x["speech"] else ""])

with open(EXP / OUT, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["episode", "video_id", "title", "speech_minutes", "non_talk_minutes", "talk_minutes", "topic_minutes",
                "share_of_talk", "harassment_minutes", "share_of_talk_without_harassment", "share_of_speech_old"])
    for e in eps:
        x = st[e["video_id"]]
        tk = (x["speech"] - x["nontalk"]) or 1
        w.writerow([e["episode"], e["video_id"], e["title"], m(x["speech"]), m(x["nontalk"]), m(tk), m(x["topic"]),
                    round(x["topic"] / tk, 4), m(x["har"]), round((x["topic"] - x["har"]) / tk, 4),
                    round(x["topic"] / (x["speech"] or 1), 4)])

T = {k: sum(x[k] for x in st.values()) for k in ["words", "segs", "speech", "empty", "nontalk", "topic", "har"]}
dur = sum(float(e["duration_seconds"] or 0) for e in eps)
# self-check: totals must match the tally's speech minutes and the earlier measured word count
assert abs(T["speech"] / 60 - 11585.8) < 0.1 and T["words"] == 1746861, T
print({"episodes": len(eps), "duration_min": m(dur), "speech_min": m(T["speech"]), "empty_min": m(T["empty"]),
       "segments": T["segs"], "words": T["words"], "topic_min": m(T["topic"]), "harassment_min": m(T["har"]),
       "non_talk_min": m(T["nontalk"]), "talk_min": m(T["speech"] - T["nontalk"]),
       "share_of_speech_old": round(T["topic"] / T["speech"], 4), "share_of_talk": round(T["topic"] / (T["speech"] - T["nontalk"]), 4),
       "share_of_talk_wo_har": round((T["topic"] - T["har"]) / (T["speech"] - T["nontalk"]), 4),
       "episodes_with_topic": sum(1 for x in st.values() if x["topic"] > 0)})
