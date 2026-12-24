ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
"""edges.py FROM TO [SEC] [CH]: print first/last SEC seconds of speech for episodes FROM..TO (1-based episode numbers)."""
import csv, sqlite3, sys
R = ROOT + ""
a, b = int(sys.argv[1]), int(sys.argv[2]); sec = float(sys.argv[3]) if len(sys.argv) > 3 else 150; ch = int(sys.argv[4]) if len(sys.argv) > 4 else 95
eps = [e for e in csv.DictReader(open(R + "data/exports/bilal_bellil/episodes.csv", encoding="utf-8-sig")) if a <= int(e["episode"]) <= b]
c = sqlite3.connect(R + "data/darija.sqlite")
for e in eps:
    rows = c.execute("select segment_id,start_seconds,end_seconds,text from transcript_segments where video_id=? and trim(text)<>'' order by start_seconds", (e["video_id"],)).fetchall()
    t0, t1 = rows[0][1], rows[-1][2]
    print(f"##### ep{e['episode']} {e['video_id']}")
    head = [r for r in rows if r[1] < t0 + sec]; tail = [r for r in rows if r[2] > t1 - sec]
    for r in head: print(f"{r[0]} {int(r[1])} {r[3][:ch]}")
    print("  ...")
    for r in tail: print(f"{r[0]} {int(r[1])} {r[3][:ch]}")
