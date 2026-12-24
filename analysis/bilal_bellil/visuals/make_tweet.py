"""Builds tweet.html (1600x900, 16:9) from data/summary.json: one number and a 10x10 grid.
Render: chrome --headless=new --force-device-scale-factor=2 --window-size=1600,900 --screenshot=tweet.png tweet.html"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
S = json.load(open(HERE.parent / "data" / "summary.json", encoding="utf-8"))
conf = S["results_share_of_real_talk"]["v3_confirmed_incl_deep"]
share, hrs, talk = conf["share"] * 100, conf["minutes"] / 60, S["denominator"]["real_talk_hours"]
assert 0 < share < 100
full, part = int(share), share - int(share)
cells = []
for i in range(100):  # one square = 1% of the talk; the last blue square is filled in part
    if i < full:
        cells.append('<div class="c on"></div>')
    elif i == full:
        cells.append(f'<div class="c"><div class="on" style="width:{part*100:.0f}%;height:100%;border-radius:4px 0 0 4px"></div></div>')
    else:
        cells.append('<div class="c"></div>')

html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:1600px;height:900px;background:#fff;font-family:"Segoe UI",system-ui,sans-serif;color:#191919}}
.wrap{{display:flex;height:100%;padding:80px 96px 56px;gap:80px}}
.left{{flex:1;display:flex;flex-direction:column}}
h1{{font-size:56px;font-weight:600;line-height:1.15;letter-spacing:-.5px}}
.big{{font-size:200px;font-weight:600;line-height:.95;letter-spacing:-6px;color:#257de0;margin-top:40px}}
.lead{{font-size:34px;line-height:1.35;margin-top:18px}}
.lead span{{color:#666}}
.foot{{margin-top:auto;font-size:20px;color:#666;line-height:1.45}}
.right{{width:560px;display:flex;flex-direction:column;justify-content:center}}
.grid{{display:grid;grid-template-columns:repeat(10,1fr);gap:8px}}
.c{{aspect-ratio:1;background:#e6e6e6;border-radius:4px;overflow:hidden}}
.on{{background:#257de0}}
.cap{{font-size:22px;color:#666;margin-top:18px;line-height:1.4}}
</style></head><body><div class="wrap">
<div class="left">
<h1>How much of <b dir="rtl">بلال بالليل</b><br>is about sex?</h1>
<div class="big">{share:.1f}%</div>
<div class="lead">of all the talk in 99 episodes.<br><span>That's {hrs:.1f} hours out of {talk:.0f}.</span></div>
<div class="foot">Sex talk and sexual talk about girls. Intros, outros, music and silence not counted.<br>Transcribed with fihrIA-ASR; every counted second checked by an AI reviewer.</div>
</div>
<div class="right"><div class="grid">{''.join(cells)}</div>
<div class="cap">Out of every 100 minutes of talk,<br><b style="color:#191919">{share:.1f} are about sex.</b></div></div>
</div></body></html>"""
open(HERE / "tweet.html", "w", encoding="utf-8").write(html)
