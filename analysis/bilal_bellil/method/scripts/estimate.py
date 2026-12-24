ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
"""estimate.py -> stratified ratio estimate of sexualized-talk minutes, 95% bootstrap CI resampling episodes within strata.
Inputs: sample_units.json (sample.py), sample_yes.txt (unit|ids|note; units not listed = no new on-topic segments).
Denominator = real talk: speech minus known empty segments (empty_segments.csv, removed from strata and units)
minus the estimated leftover empty time (mid_units.json + mid_judged.txt, point sample over the rest)."""
import csv
import json, random, sqlite3
S = json.load(open("sample_units.json", encoding="utf-8"))
yes = {l.split("|")[0]: {int(x) for x in l.split("|")[1].split()} for l in open("sample_yes.txt", encoding="utf-8") if l.strip()}
c = sqlite3.connect(ROOT + "data/darija.sqlite")
dur = dict(c.execute("select segment_id,end_seconds-start_seconds from transcript_segments"))
EXP = ROOT + "data/exports/"
EMPTY = {int(r["segment_id"]) for r in csv.DictReader(open(EXP + "bilal_bellil/empty_segments.csv", encoding="utf-8-sig"))}
Bseg = {s for l in open(EXP + "windows/girls_ctx.jsonl", encoding="utf-8") for s in json.loads(l)["segment_ids"]}
M = json.load(open("mid_units.json")); mid_empty = {int(l.split()[0]) for l in open("mid_judged.txt", encoding="utf-8") if l[0].isdigit()}
# points whose segment was later marked empty (outro marks moved earlier) are dropped; the frame is what is left
mid = [i in mid_empty for i, sid in enumerate(M["ids"]) if sid not in EMPTY]
for u in S["units"]:
    assert yes.get(u["unit"], set()) <= set(u["ids"]), u["unit"]   # only segments inside the unit count
    assert not (yes.get(u["unit"], set()) & EMPTY)
    u["m"], u["y"] = sum(dur[s] for s in u["ids"] if s not in EMPTY), sum(dur[s] for s in yes.get(u["unit"], ()))
T = dict(S["totals_sec"])
K = sum(dur[s] for s in EMPTY)
for s in EMPTY: T["B" if s in Bseg else "C"] -= dur[s]     # A (counted topic) holds no empty segment

def est(units):
    tot = T["A"]
    for st in "BC":
        us = [u for u in units if u["stratum"] == st]
        tot += sum(u["y"] for u in us) / sum(u["m"] for u in us) * T[st]
    return tot
speech = sum(T.values())                          # speech after removing known empty
frame = speech - T["A"]                           # what the mid sample covers: known-empty and topic segments are out
assert 0 < M["frame_sec"] - frame < 3600          # only the moved outro marks may shrink it
talk = lambda flags: speech - sum(flags) / len(flags) * frame
point = est(S["units"]); talk0 = talk(mid)
rng, boots = random.Random(7), []
for _ in range(4000):
    res = []
    for st in "BC":
        by = {}
        for u in S["units"]:
            if u["stratum"] == st: by.setdefault(u["video"], []).append(u)
        vs = list(by)
        for v in rng.choices(vs, k=len(vs)): res += by[v]
    boots.append(est(res) / talk(rng.choices(mid, k=len(mid))))
boots.sort()
lo, hi = boots[int(.025 * len(boots))], boots[int(.975 * len(boots))]   # shares of real talk
nB = sum(u["stratum"] == "B" for u in S["units"]); nC = len(S["units"]) - nB
yB = sum(1 for u in S["units"] if u["stratum"] == "B" and u["y"]); yC = sum(1 for u in S["units"] if u["stratum"] == "C" and u["y"])
# rule of three: 0 hits in n units -> true unit rate < 3/n (95%); upper bound on C as share of its minutes
c_upper_min = 3 / nC * T["C"] / 60 if yC == 0 else None
print({"A_min": round(T["A"]/60,1), "B_units": nB, "B_yes_units": yB, "C_units": nC, "C_yes_units": yC,
       "B_yes_share_of_sampled_min": round(sum(u["y"] for u in S["units"] if u["stratum"]=="B")/sum(u["m"] for u in S["units"] if u["stratum"]=="B"),4),
       "known_empty_min": round(K/60,1), "mid_empty_points": f"{sum(mid)}/{len(mid)}", "frame_min": round(frame/60,1),
       "est_leftover_empty_min": round((speech - talk0)/60,1), "real_talk_min": round(talk0/60,1),
       "confirmed_share_of_real_talk": round(T["A"]/talk0,4), "confirmed_share_after_known_empty": round(T["A"]/speech,4),
       "estimate_min": round(point/60,1), "estimate_share": round(point/talk0,4),
       "ci95_share": (round(lo,4), round(hi,4)),
       "C_rule_of_three_upper_min": round(c_upper_min,1) if c_upper_min else None})
