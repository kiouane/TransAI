"""Topic windows: find segments that mention a topic (word list) and cut context windows around them.

Matching runs on a normalized copy of the text (see normalize); the raw text is never changed and is
what the windows show. Timestamps are the segments' own (silero_vad_segment): a window spans whole
segments, so its duration is an upper bound on how long the topic was discussed.
"""
import csv
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

TIERS = ("strong", "insult", "context")
IGNORE = "ignore"  # lexicon section: exact word forms that must never count (e.g. تاكسي = تا+كس+ي)
ARABIC = re.compile(r"[\u0600-\u06FF]")
_MAP = str.maketrans({"ة": "ه", "ى": "ي", "ـ": None, "ڭ": "ك", "گ": "ك", "ک": "ك", "ی": "ي"})
# Darija/Arabic clitics glued to a word: و ف + ب ل ك د كي كا غا تا + ال/ل  (e.g. والماتش، لكورة، كيلعب)
PRE = r"(?:[وف]?(?:ب|ل|ك|د|كي|كا|غا|غ|تا)?(?:ال|ل)?)"
# Possessive/plural endings. No ه: جنسي+ه would match جنسيه (nationality, after ة->ه).
SUF = r"(?:ها|هم|كم|نا|ات|ين|ك|و|ي)?"
SUF_T = r"(?:ها|هم|كم|نا|ك|و|ي)"  # ة is written ت before an ending: ترمة -> ترمتها


def normalize(text: str) -> str:
    """Search form: no diacritics/tatweel, unified Arabic letter variants, lowercase, no punctuation,
    letters stretched 3+ times cut to one (ههههه -> ه, niiiik -> nik)."""
    t = unicodedata.normalize("NFKD", text or "")  # أ إ آ ؤ ئ -> base letter + combining hamza/madda
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).lower().translate(_MAP)
    t = re.sub(r"[\W_]+", " ", t)
    # keep one-letter tokens like "zzz" whole; otherwise "zzz" would become "x"
    return " ".join(w if len(set(w)) == 1 else re.sub(r"(.)\1{2,}", r"\1", w) for w in t.split())


def load_lexicon(path: Path) -> dict:
    """File format: '[tier]' headers (strong / insult / context / ignore), '#' comments, terms separated
    by newlines or commas (, or ،). Returns {normalized term: tier}; [ignore] entries get tier 'ignore'."""
    terms, tier = {}, None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            tier = line[1:-1].strip().lower()
            if tier not in TIERS + (IGNORE,):
                raise ValueError(f"{path}: unknown tier [{tier}], use one of {TIERS + (IGNORE,)}")
            continue
        if tier is None:
            raise ValueError(f"{path}: term before any [tier] header: {line!r}")
        for raw in re.split(r"[,،]", line):
            t = normalize(raw)
            if tier != IGNORE and ARABIC.search(t) and t.startswith("ال") and len(t) > 4:
                t = t[2:]  # the article is already covered by PRE
            if t:
                terms.setdefault(t, tier)  # first tier wins if a term is listed twice
    return terms


class Matcher:
    def __init__(self, terms: dict):
        self.ignore = {t for t, tier in terms.items() if tier == IGNORE}
        self.tier = {t: tier for t, tier in terms.items() if tier != IGNORE}
        alt = lambda ts: "|".join(re.escape(t) for t in sorted(ts, key=len, reverse=True))  # noqa: E731
        ar = [t for t in self.tier if ARABIC.search(t)]
        la = [t for t in self.tier if not ARABIC.search(t)]
        self.t_form = {t[:-1] + "ت": t for t in ar if t.endswith("ه") and " " not in t}
        parts = []
        if ar:
            parts.append(rf"(?<!\w){PRE}(?P<ar>{alt(ar)}){SUF}(?!\w)")
        if self.t_form:
            parts.append(rf"(?<!\w){PRE}(?P<art>{alt(self.t_form)}){SUF_T}(?!\w)")
        if la:
            parts.append(rf"(?<!\w)(?P<la>{alt(la)})s?(?!\w)")  # optional plural s
        self.rx = re.compile("|".join(parts)) if parts else None

    def find(self, text: str) -> list:
        """[(term, tier, matched normalized text)] for every hit in text."""
        if not self.rx:
            return []
        out = []
        for m in self.rx.finditer(normalize(text)):
            if m.group(0) in self.ignore:
                continue
            term = m.group(m.lastgroup)
            term = self.t_form.get(term, term) if m.lastgroup == "art" else term
            out.append((term, self.tier[term], m.group(0)))
        return out


SEGMENTS_SQL = """
SELECT s.segment_id, s.video_id, s.start_seconds, s.end_seconds, s.text,
       v.title, v.url AS video_url, v.publication_date, v.channel_id
FROM transcript_segments s JOIN videos v USING(video_id)
WHERE s.text IS NOT NULL AND v.processing_status = 'done'
ORDER BY v.publication_date, s.video_id, s.start_seconds
"""


def find_windows(conn, matcher: Matcher, tiers=TIERS, before=1, after=1, context_s=None, only=None):
    """Yields one window per run of hit segments, widened by `before`/`after` neighbours (or, with
    context_s, by every segment overlapping context_s seconds before/after the hit); overlapping or
    touching windows are merged. `only`: a set of video ids to search, None = all done videos."""
    by_video = {}
    for r in conn.execute(SEGMENTS_SQL):
        if only is None or r["video_id"] in only:
            by_video.setdefault(r["video_id"], []).append(dict(r))
    for vid, segs in by_video.items():
        hits = {}
        for i, s in enumerate(segs):
            found = [h for h in matcher.find(s["text"]) if h[1] in tiers]
            if found:
                hits[i] = found
        spans = []
        for i in sorted(hits):
            if context_s is None:
                lo, hi = max(0, i - before), min(len(segs) - 1, i + after)
            else:
                t0, t1 = segs[i]["start_seconds"] - context_s, segs[i]["end_seconds"] + context_s
                lo = next(k for k in range(i + 1) if segs[k]["end_seconds"] > t0)
                hi = max(k for k in range(i, len(segs)) if segs[k]["start_seconds"] < t1)
            if spans and lo <= spans[-1][1] + 1:
                spans[-1][1] = hi
            else:
                spans.append([lo, hi])
        for n, (lo, hi) in enumerate(spans, 1):
            part = segs[lo:hi + 1]
            yield {
                "window_id": f"{vid}#{n}",
                "video_id": vid,
                "title": part[0]["title"],
                "publication_date": part[0]["publication_date"],
                "channel_id": part[0]["channel_id"],
                "link": f"{part[0]['video_url']}&t={int(part[0]['start_seconds'])}s",
                "start_seconds": part[0]["start_seconds"],
                "end_seconds": part[-1]["end_seconds"],
                "segment_ids": [s["segment_id"] for s in part],
                "hit_segment_ids": [segs[i]["segment_id"] for i in range(lo, hi + 1) if i in hits],
                "matches": [{"segment_id": segs[i]["segment_id"], "term": t, "tier": tier, "heard": h}
                            for i in range(lo, hi + 1) for t, tier, h in hits.get(i, [])],
                "segments": [{"segment_id": s["segment_id"], "start": s["start_seconds"],
                              "end": s["end_seconds"], "hit": lo + k in hits, "text": s["text"]}
                             for k, s in enumerate(part)],
            }


def _hms(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600:02}:{sec % 3600 // 60:02}:{sec % 60:02}"


def write_windows(conn, lexicon: Path, out_dir: Path, tiers=TIERS, before=1, after=1, context_s=None,
                  only=None) -> dict:
    matcher = Matcher(load_lexicon(lexicon))
    name = Path(lexicon).stem
    out_dir.mkdir(parents=True, exist_ok=True)
    wins = list(find_windows(conn, matcher, tiers, before, after, context_s, only))
    terms, term_videos, examples = Counter(), {}, {}
    with open(out_dir / f"{name}.jsonl", "w", encoding="utf-8", newline="\n") as fj, \
            open(out_dir / f"{name}.txt", "w", encoding="utf-8") as ft:
        ft.write(f"Topic windows for word list '{name}' (tiers: {', '.join(tiers)}).\n"
                 "Lines marked * contain a listed word. Times are segment-level, not word-level.\n"
                 "Full transcript of each video: exports/raw/txt/<video_id>.txt\n\n")
        for w in wins:
            fj.write(json.dumps(w, ensure_ascii=False) + "\n")
            found = sorted({f"{m['term']} ({m['tier']})" for m in w["matches"]})
            ft.write(f"=== {w['window_id']} | {w['title']} | {w['publication_date']} | "
                     f"{_hms(w['start_seconds'])}-{_hms(w['end_seconds'])}\n{w['link']}\nwords: {', '.join(found)}\n")
            for s in w["segments"]:
                ft.write(f"{'*' if s['hit'] else ' '} [{_hms(s['start'])}] (seg {s['segment_id']}) {s['text']}\n")
            ft.write("\n")
            for m in w["matches"]:
                terms[m["term"]] += 1
                term_videos.setdefault(m["term"], set()).add(w["video_id"])
                examples.setdefault(m["term"], next(s["text"] for s in w["segments"]
                                                    if s["segment_id"] == m["segment_id"]))
    # Per-word counts: the first thing to read when cleaning the list (a word with many hits
    # and a bad example is a false positive to remove or move to a weaker tier).
    with open(out_dir / f"{name}_terms.csv", "w", encoding="utf-8-sig", newline="") as f:
        w_ = csv.writer(f)
        w_.writerow(["term", "tier", "hits", "videos", "example"])
        for t, n in terms.most_common():
            w_.writerow([t, matcher.tier[t], n, len(term_videos[t]), examples[t][:300]])
    verdicts = out_dir / f"{name}_verdicts.csv"
    if not verdicts.exists():  # never overwrite: it holds the AI's / reviewer's judgements
        with open(verdicts, "w", encoding="utf-8-sig", newline="") as f:
            w_ = csv.writer(f)
            w_.writerow(VERDICT_COLUMNS)
            w_.writerows([w["window_id"], "", "", ""] for w in wins)
    total = [0, 0.0]
    for vid, n, d in conn.execute("SELECT s.video_id, COUNT(*), SUM(end_seconds-start_seconds) FROM transcript_segments s "
                                  "JOIN videos v USING(video_id) WHERE TRIM(s.text) <> '' AND "
                                  "v.processing_status='done' GROUP BY s.video_id"):
        if only is None or vid in only:
            total[0] += n; total[1] += d
    win_s = sum(w["end_seconds"] - w["start_seconds"] for w in wins)
    return {"windows": len(wins), "hit_segments": sum(len(w["hit_segment_ids"]) for w in wins),
            "segments": total[0], "window_minutes": round(win_s / 60, 1),
            "speech_minutes": round(total[1] / 60, 1),
            "window_share_of_speech": round(win_s / total[1], 3) if total[1] else 0,
            "files": [str(out_dir / f"{name}{s}") for s in (".jsonl", ".txt", "_terms.csv", "_verdicts.csv")]}


VERDICT_COLUMNS = ["window_id", "verdict", "segment_ids", "note"]
VERDICTS = {"yes", "no", "unsure"}


def tally(conn, lexicon: Path, out_dir: Path, only=None) -> dict:
    """Share of speech time judged on-topic, from <name>_verdicts.csv (filled by an AI or a person).
    A 'yes' window counts the segments listed in segment_ids, or its hit segments if that is empty.
    segment_ids may name any segment of the window's video (the reviewer may have read a wider context).
    `only`: the same video-id set given to write_windows, so videos with no window count as 0.
    Segment-level: a counted segment adds its whole duration, so this slightly overstates the time.
    Speech time = segments with non-empty text (VAD regions; empty model output is not speech)."""
    name = Path(lexicon).stem
    wins = {}
    with open(out_dir / f"{name}.jsonl", encoding="utf-8") as f:
        for line in f:
            w = json.loads(line)
            wins[w["window_id"]] = w
    counted = {"yes": set(), "unsure": set()}
    counts, errors, judged = Counter(), [], set()
    seg_video = dict(conn.execute("SELECT segment_id, video_id FROM transcript_segments"))
    with open(out_dir / f"{name}_verdicts.csv", encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 2):
            wid, v = (row.get("window_id") or "").strip(), (row.get("verdict") or "").strip().lower()
            if not v:
                continue
            if wid not in wins:
                errors.append(f"line {n}: unknown window_id {wid!r} (windows rebuilt after judging?)")
                continue
            if v not in VERDICTS:
                errors.append(f"line {n}: verdict {v!r} is not one of yes/no/unsure")
                continue
            ids = [int(x) for x in re.findall(r"\d+", row.get("segment_ids") or "")]
            if bad := {i for i in ids if seg_video.get(i) != wins[wid]["video_id"]}:
                errors.append(f"line {n}: segment_ids {sorted(bad)} are not in the video of window {wid}")
                continue
            judged.add(wid)
            counts[v] += 1
            if v in counted:
                counted[v].update(ids or wins[wid]["hit_segment_ids"])
    if errors:
        raise ValueError("verdict file has errors:\n" + "\n".join(errors))
    counted["unsure"] -= counted["yes"]
    videos = {}
    for r in conn.execute("SELECT s.segment_id, s.video_id, s.end_seconds - s.start_seconds AS d, v.title, "
                          "v.publication_date FROM transcript_segments s JOIN videos v USING(video_id) "
                          "WHERE TRIM(s.text) <> '' AND v.processing_status='done'"):
        if only is not None and r["video_id"] not in only:
            continue
        v = videos.setdefault(r["video_id"], {"video_id": r["video_id"], "title": r["title"],
                                              "publication_date": r["publication_date"],
                                              "speech_s": 0.0, "yes_s": 0.0, "unsure_s": 0.0})
        v["speech_s"] += r["d"]
        v["yes_s"] += r["d"] if r["segment_id"] in counted["yes"] else 0
        v["unsure_s"] += r["d"] if r["segment_id"] in counted["unsure"] else 0
    rows = sorted(videos.values(), key=lambda v: (v["publication_date"] or "", v["video_id"]))
    with open(out_dir / f"{name}_tally.csv", "w", encoding="utf-8-sig", newline="") as f:
        w_ = csv.writer(f)
        w_.writerow(["video_id", "title", "publication_date", "speech_minutes", "topic_minutes",
                     "unsure_minutes", "share_min", "share_max"])
        for v in rows:
            sp = v["speech_s"] or 1
            w_.writerow([v["video_id"], v["title"], v["publication_date"], round(v["speech_s"] / 60, 2),
                         round(v["yes_s"] / 60, 2), round(v["unsure_s"] / 60, 2),
                         round(v["yes_s"] / sp, 4), round((v["yes_s"] + v["unsure_s"]) / sp, 4)])
    speech = sum(v["speech_s"] for v in rows)
    yes_s, unsure_s = sum(v["yes_s"] for v in rows), sum(v["unsure_s"] for v in rows)
    return {"windows": len(wins), "judged": len(judged), "unjudged": len(wins) - len(judged),
            "verdicts": dict(counts), "speech_minutes": round(speech / 60, 1),
            "topic_minutes": round(yes_s / 60, 1), "unsure_minutes": round(unsure_s / 60, 1),
            "share_min": round(yes_s / speech, 4) if speech else 0,
            "share_max": round((yes_s + unsure_s) / speech, 4) if speech else 0,
            "per_video": str(out_dir / f"{name}_tally.csv")}
