ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[4]) + "/"  # repo root
"""segs.py a-b[,a-b...] -> full text of segment ranges; '+' = already counted (sex_talk or girls_talk yes)."""
import csv, sqlite3, sys
D = ROOT + "data/exports/windows/"
cnt = set()
for n in ("sex_talk", "girls_talk"):
    for r in csv.DictReader(open(D + n + "_verdicts.csv", encoding="utf-8-sig")):
        if r["verdict"] == "yes": cnt |= {int(x) for x in r["segment_ids"].split()}
c = sqlite3.connect(ROOT + "data/darija.sqlite")
for rg in sys.argv[1].split(","):
    a, b = map(int, rg.split("-")); print("-----", rg)
    for sid, t in c.execute("select segment_id,text from transcript_segments where segment_id between ? and ? and trim(text)<>'' order by segment_id", (a, b)):
        print(f"{'+' if sid in cnt else ' '}{sid} {t}")
