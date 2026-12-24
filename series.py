"""Copy the numbered "بلال بالليل - الحلقة N" episodes (1-99) into data/exports/bilal_bellil/.
Reads the database and the existing exports; changes nothing in them.
    python series.py"""
import csv, json, re, shutil, sqlite3, sys
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "exports" / "bilal_bellil"
NO_NUMBER = {"nGTSIcJMIo0": 62}  # title ends in "الحلقة" with no number; dated between 61 and 63
EP = re.compile(r"بلا+ل باللّ?يل\s*-\s*الحلقة\s*(\d+)")


def episodes(db):
    eps = {}
    for vid, title, date, dur, status in sqlite3.connect(db).execute(
            "SELECT video_id, title, publication_date, duration_seconds, processing_status FROM videos"):
        m = EP.search(title)
        n = int(m.group(1)) if m else NO_NUMBER.get(vid)
        if n:
            assert n not in eps, f"episode {n} appears twice"
            eps[n] = dict(episode=n, video_id=vid, title=title, publication_date=date,
                          duration_seconds=dur, status=status, url=f"https://www.youtube.com/watch?v={vid}")
    assert sorted(eps) == list(range(1, 100)), f"missing: {sorted(set(range(1, 100)) - set(eps))}"
    return eps


def main():
    eps = episodes(DATA / "darija.sqlite")
    by_vid = {e["video_id"]: e["episode"] for e in eps.values()}
    for sub in ("srt", "txt"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
        for vid, n in by_vid.items():
            shutil.copy(DATA / "exports" / "raw" / sub / f"{vid}.{sub}", OUT / sub / f"EP{n:02d}_{vid}.{sub}")
    with open(OUT / "episodes.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(eps[1]))
        w.writeheader(); w.writerows(eps[n] for n in sorted(eps))
    rows = 0
    with open(DATA / "exports" / "dataset.jsonl", encoding="utf-8") as src, \
         open(OUT / "dataset.jsonl", "w", encoding="utf-8") as dst:
        for line in src:
            vid = json.loads(line)["video_id"]
            if vid in by_vid:
                dst.write(line); rows += 1
    with open(DATA / "exports" / "dataset.csv", encoding="utf-8-sig", newline="") as src, \
         open(OUT / "dataset.csv", "w", encoding="utf-8-sig", newline="") as dst:
        r = csv.DictReader(src); w = csv.DictWriter(dst, fieldnames=["episode"] + r.fieldnames)
        w.writeheader()
        for row in r:
            if row["video_id"] in by_vid:
                w.writerow({"episode": by_vid[row["video_id"]], **row})
    not_done = [n for n, e in eps.items() if e["status"] != "done"]
    print(f"99 episodes, {rows} segments -> {OUT}" + (f"  (not transcribed: {not_done})" if not_done else ""))


if __name__ == "__main__":
    sys.exit(main())
