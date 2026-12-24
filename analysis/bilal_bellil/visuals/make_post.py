"""Builds post.html (1080x1350 social image) from the v3 per-episode results."""
import csv, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "data" / "sexual_talk_v3_by_episode.csv"
R = sorted(csv.DictReader(open(SRC, encoding="utf-8-sig")), key=lambda r: int(r["episode"]))
assert len(R) == 99
ep = [(int(r["episode"]), float(r["share_of_talk"]), float(r["harassment_minutes"]) / float(r["talk_minutes"])) for r in R]
# self-check: harassment share never exceeds topic share
assert all(h <= s + 1e-3 for _, s, h in ep)

# ---- per-episode bar chart geometry
W, H, L, T, B = 952, 500, 44, 14, 34      # svg width/height, left pad, top pad, bottom pad
ymax = 0.45
step = (W - L - 8) / 99; bw = step - 2      # 2px surface gap between bars
y = lambda v: T + (H - T - B) * (1 - v / ymax)
base = y(0)
parts = []
for g in (0, .1, .2, .3, .4):              # recessive grid
    parts.append(f'<line x1="{L}" x2="{W}" y1="{y(g):.1f}" y2="{y(g):.1f}" class="grid"/>'
                 f'<text x="{L-8}" y="{y(g)+4:.1f}" class="tick" text-anchor="end">{int(g*100)}%</text>')
for i, (n, s, h) in enumerate(ep):
    x = L + 4 + i * step
    if s <= 0: continue
    other = s - h
    yh = y(h)                                # harassment segment sits on the baseline
    if h > 0:
        r = 2 if other < 0.004 else 0
        parts.append(f'<path d="M{x:.1f},{base} V{yh+r:.1f} q0,-{r} {r},-{r} h{bw-2*r:.1f} q{r},0 {r},{r} V{base} Z" class="har"/>')
    if other > 0.0005:
        top = y(s); bot = yh - (2 if h > 0 else 0)   # 2px gap between stacked segments
        if bot - top < 1: bot = top + 1
        parts.append(f'<path d="M{x:.1f},{bot:.1f} V{top+2:.1f} q0,-2 2,-2 h{bw-4:.1f} q2,0 2,2 V{bot:.1f} Z" class="oth"/>')
for n in (1, 25, 50, 75, 99):
    x = L + 4 + (n - 1) * step + bw / 2
    parts.append(f'<text x="{x:.1f}" y="{H-12}" class="tick" text-anchor="middle">{n}</text>')
# direct labels on the top 3 only (selective)
for n, s, h in sorted(ep, key=lambda e: -e[1])[:3]:
    x = L + 4 + (n - 1) * step + bw / 2
    parts.append(f'<text x="{x+8:.1f}" y="{y(s)+4:.1f}" class="lab">Ep {n} · {s*100:.0f}%</text>')
svg = f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Share of real talk that is sex talk, per episode">{"".join(parts)}</svg>'

# ---- where the 209 hours go (tall segmented bar), hours from the benchmark
hrs = [("Sex &amp; girls talk", 7.8, "seg-topic"), ("Other real talk", 172.9, "seg-talk"),
       ("Intros, outros, filler", 12.4, "seg-fill"), ("Silence &amp; music", 16.3, "seg-sil")]
tot = sum(h for _, h, _ in hrs); assert abs(tot - 209.4) < 0.1
blocks = "".join(f'<div class="blk {c}" style="flex:{h}">{f"{h/tot*100:.0f}%" if h/tot > .12 else ""}</div>' for _, h, c in hrs)
legend = "".join(f'<span class="li"><i class="{c}"></i>{n} <b>{h:.1f} h</b></span>' for n, h, c in hrs)

html = open(HERE / "post_template.html", encoding="utf-8").read().replace("{{SVG}}", svg).replace("{{BLOCKS}}", blocks).replace("{{LEGEND}}", legend)
open(HERE / "post.html", "w", encoding="utf-8").write(html)
print("ok")
