ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
import csv, sqlite3, sys
R = ROOT + ""
eps = {e["episode"]: e["video_id"] for e in csv.DictReader(open(R + "data/exports/bilal_bellil/episodes.csv", encoding="utf-8-sig"))}
c = sqlite3.connect(R + "data/darija.sqlite")
for arg in sys.argv[1:]:
    ep, a, b = arg.split(":"); a, b = float(a), float(b)
    print("#####", ep)
    for r in c.execute("select segment_id,start_seconds,text from transcript_segments where video_id=? and trim(text)<>'' and start_seconds>=? and start_seconds<? order by start_seconds", (eps[ep], a, b)):
        print(r[0], int(r[1]), r[2][:110])
