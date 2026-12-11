"""Renders the one-page, self-contained HTML report (no network, no external files)."""

from __future__ import annotations

import math
from html import escape as esc

from moodfish.report.metrics import PHASES, opponent_label
from moodfish.report.summary import blunder_story, roll_lines

STATUS_ICON = {"pass": "✓", "warn": "▲", "fail": "✕", "na": "–"}
STATUS_WORD = {"pass": "Pass", "warn": "Warning", "fail": "Fail", "na": "Not enough data"}

CSS = """
.rep{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;
--grid:#e1e0d9;--axis:#c3c2b7;--ring:rgba(11,11,11,.10);--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;
--good:#0ca30c;--warning:#fab219;--critical:#d03b3b;--okink:#006300}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .rep{color-scheme:dark;--page:#0d0d0d;
--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--grid:#2c2c2a;--axis:#383835;--ring:rgba(255,255,255,.10);
--s1:#3987e5;--s2:#d95926;--s3:#199e70;--okink:#0ca30c}}
:root[data-theme="dark"] .rep{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;
--grid:#2c2c2a;--axis:#383835;--ring:rgba(255,255,255,.10);--s1:#3987e5;--s2:#d95926;--s3:#199e70;--okink:#0ca30c}
body{margin:0;background:var(--page)}
.rep{font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--page);padding:24px 16px 64px}
.wrap{max-width:900px;margin:0 auto}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 12px}
.sub{color:var(--ink2);margin:0 0 20px}
.card{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:16px 18px;margin:0 0 12px}
.hero{display:flex;gap:28px;flex-wrap:wrap;align-items:baseline}
.hero .n{font-size:48px;line-height:1.1;font-weight:650}.hero .l{color:var(--ink2);font-size:13px}
.lead{margin:14px 0 0;color:var(--ink)}
.chk{display:flex;gap:12px;align-items:flex-start}
.ic{flex:none;width:24px;height:24px;border-radius:50%;display:grid;place-items:center;font-size:13px;font-weight:700;color:#fff;margin-top:2px}
.ic.pass{background:var(--good)}.ic.warn{background:var(--warning);color:#0b0b0b}.ic.fail{background:var(--critical)}.ic.na{background:var(--muted)}
.chk h3{font-size:16px;margin:0}.chk .st{font-size:12px;color:var(--ink2);margin-left:8px;font-weight:600;letter-spacing:.02em}
.chk p{margin:4px 0 0}
details{margin-top:8px;color:var(--ink2);font-size:14px}summary{cursor:pointer;color:var(--ink2)}
details ul{margin:6px 0 0 18px;padding:0}details .crit{margin:6px 0}
.fix{margin-top:8px;padding:8px 10px;border-left:3px solid var(--s1);background:var(--page);border-radius:0 6px 6px 0;color:var(--ink)}
table{border-collapse:collapse;width:100%;font-size:14px}.scroll{overflow-x:auto}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:middle}
th{color:var(--ink2);font-weight:600;font-size:12px}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.seg{display:flex;gap:2px;height:8px;width:180px;border-radius:4px;overflow:hidden}
.seg i{display:block;height:100%}.seg i:first-child{border-radius:4px 0 0 4px}.seg i:last-child{border-radius:0 4px 4px 0}
.s1{background:var(--s1)}.s2{background:var(--s2)}.s3{background:var(--s3)}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--ink2);margin:0 0 8px}
.legend span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;background:var(--c)}
svg{display:block;max-width:100%;height:auto}svg text{font:12px system-ui,-apple-system,"Segoe UI",sans-serif}
.mark{outline:none}.mark:hover .bar,.mark:focus .bar{filter:brightness(1.12)}
.mark:focus-visible .hit{outline:2px solid var(--s1)}
#tip{position:fixed;z-index:9;pointer-events:none;background:var(--surface);color:var(--ink);border:1px solid var(--axis);
border-radius:8px;padding:6px 10px;font-size:13px;white-space:pre-line;max-width:320px;display:none;box-shadow:0 2px 8px var(--ring)}
#theme{position:fixed;top:10px;right:12px;z-index:8;font:600 12px system-ui,-apple-system,"Segoe UI",sans-serif;padding:4px 12px;border-radius:14px;border:1px solid var(--axis);background:var(--surface);color:var(--ink2);cursor:pointer}
#theme:hover{color:var(--ink)}#theme:focus-visible{outline:2px solid var(--s1)}@media print{#theme{display:none}}
.blunder{padding:10px 0;border-bottom:1px solid var(--grid)}.blunder b{font-weight:650}
.small{font-size:13px;color:var(--ink2)}.tv{margin-top:6px}
.cmp .up{color:var(--okink)}.cmp .down{color:var(--critical)}
.pill{display:inline-block;padding:0 8px;border-radius:10px;border:1px solid var(--axis);font-size:12px;color:var(--ink2)}
"""

JS = """
(function(){var tip=document.getElementById('tip');
function show(e,el){tip.textContent=el.getAttribute('data-tip');tip.style.display='block';
var r=el.getBoundingClientRect();var x=(e&&e.clientX!=null&&e.type!=='focus')?e.clientX+14:r.right+8;
var y=(e&&e.clientY!=null&&e.type!=='focus')?e.clientY+14:r.top;
var w=tip.offsetWidth,h=tip.offsetHeight;if(x+w>innerWidth-8)x=Math.max(8,innerWidth-w-8);if(y+h>innerHeight-8)y=Math.max(8,y-h-28);
tip.style.left=x+'px';tip.style.top=y+'px';}
function hide(){tip.style.display='none';}
document.querySelectorAll('[data-tip]').forEach(function(el){
el.addEventListener('pointermove',function(e){show(e,el)});el.addEventListener('pointerenter',function(e){show(e,el)});
el.addEventListener('pointerleave',hide);el.addEventListener('focus',function(e){show(e,el)});el.addEventListener('blur',hide);});})();
"""


def _nice_max(v: float) -> float:
    if v <= 0:
        return 1.0
    mag = 10 ** math.floor(math.log10(v))
    # Multipliers chosen so that halving the maximum gives a round tick (0 / 25 / 50, 0 / 3 / 6, ...).
    for m in (1, 2, 4, 6, 8, 10):
        if m * mag >= v * 1.05:
            return m * mag
    return 10 * mag


def _bar_path(x: float, y: float, w: float, h: float, r: float = 4) -> str:
    """Horizontal bar: square at the baseline (left), 4px rounded at the data end (right)."""
    if w <= 0:
        return ""
    r = min(r, w / 2, h / 2)
    return (f"M{x:.1f},{y:.1f}h{w - r:.1f}a{r},{r} 0 0 1 {r},{r}v{h - 2 * r:.1f}a{r},{r} 0 0 1 {-r},{r}h{-(w - r):.1f}z")


def _col_path(x: float, y_top: float, w: float, h: float, r: float = 4) -> str:
    """Column: square at the baseline (bottom), rounded top."""
    if h <= 0:
        return ""
    r = min(r, w / 2, h)
    y_bot = y_top + h
    return (f"M{x:.1f},{y_bot:.1f}v{-(h - r):.1f}a{r},{r} 0 0 1 {r},{-r}h{w - 2 * r:.1f}a{r},{r} 0 0 1 {r},{r}v{h - r:.1f}z")


# Dark mode: "auto" follows the system setting (the CSS above), "light" and "dark" force it. The choice is kept in
# localStorage (when the browser allows it for a saved file) and applied before the page is drawn, so there is no flash.
THEME_EARLY = ("try{var t=localStorage.getItem('moodfish-theme');"
               "if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}")
THEME_JS = ("(function(){var order=['auto','light','dark'],names={auto:'Theme: auto',light:'Theme: light',dark:'Theme: dark'},"
            "b=document.getElementById('theme'),r=document.documentElement,cur=r.getAttribute('data-theme')||'auto';"
            "function show(){b.textContent=names[cur];b.title='Click to switch between auto (system setting), light and dark'}"
            "show();b.addEventListener('click',function(){cur=order[(order.indexOf(cur)+1)%3];"
            "if(cur==='auto')r.removeAttribute('data-theme');else r.setAttribute('data-theme',cur);"
            "try{if(cur==='auto')localStorage.removeItem('moodfish-theme');else localStorage.setItem('moodfish-theme',cur)}catch(e){}"
            "show()})})();")


def hbar(items: list[dict], fmt, label: str, color: str = "var(--s1)", width: int = 720) -> str:
    """Horizontal bars. items: {label, value, tip}. Table view included."""
    row_h, bar_h, top, bottom, label_w = 38, 20, 6, 30, 130
    x0 = label_w + 10
    plot_w = width - x0 - 80
    vmax = _nice_max(max((i["value"] or 0 for i in items), default=1))
    h = top + len(items) * row_h + bottom
    p = [f'<svg viewBox="0 0 {width} {h}" role="img" aria-label="{esc(label)}">']
    for k in range(0, 3):
        t = vmax * k / 2
        x = x0 + plot_w * t / vmax
        p.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top}" y2="{h - bottom}" stroke="var(--grid)" stroke-width="1"/>')
        p.append(f'<text x="{x:.1f}" y="{h - 10}" text-anchor="middle" fill="var(--muted)">{esc(fmt(t))}</text>')
    p.append(f'<line x1="{x0}" x2="{x0}" y1="{top}" y2="{h - bottom}" stroke="var(--axis)" stroke-width="1"/>')
    for n, it in enumerate(items):
        y = top + n * row_h
        v = it["value"] or 0
        w = plot_w * v / vmax
        cy = y + row_h / 2
        p.append(f'<g class="mark" tabindex="0" data-tip="{esc(it["tip"])}"><rect class="hit" x="0" y="{y}" width="{width}" height="{row_h}" fill="transparent"/>'
                 f'<text x="{label_w}" y="{cy + 4}" text-anchor="end" fill="var(--ink2)">{esc(it["label"])}</text>'
                 f'<path class="bar" d="{_bar_path(x0, cy - bar_h / 2, w, bar_h)}" fill="{color}"/>'
                 f'<text x="{x0 + w + 8:.1f}" y="{cy + 4}" fill="var(--ink)" font-weight="600">{esc(fmt(v))}</text></g>')
    p.append("</svg>")
    rows = "".join(f"<tr><td>{esc(i['label'])}</td><td class='num'>{esc(fmt(i['value'] or 0))}</td><td>{esc(i['tip'].replace(chr(10), ' - '))}</td></tr>" for i in items)
    return "".join(p) + f"<details class='tv'><summary>Table view</summary><table><tr><th>{esc(label)}</th><th class='num'>Value</th><th>Detail</th></tr>{rows}</table></details>"


def columns(categories: list[str], series: list[dict], label: str, width: int = 640, height: int = 240) -> str:
    """Grouped columns. series: {name, color, values, tips}. Legend and table view included."""
    if not series:   # R25: nothing to draw (and no division by zero)
        return ""
    left, right, top, bottom = 44, 12, 24, 36
    plot_w, plot_h = width - left - right, height - top - bottom
    vmax = max(1, max((v for s in series for v in s["values"]), default=1))
    step = max(1, math.ceil(vmax / 5))
    vmax = step * math.ceil(vmax / step)
    slot = plot_w / max(len(categories), 1)
    bar_w = min(24, (slot - 16 - 2 * (len(series) - 1)) / len(series))
    group_w = len(series) * bar_w + (len(series) - 1) * 2
    p = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(label)}">']
    for t in range(0, vmax + 1, step):
        y = top + plot_h - plot_h * t / vmax
        p.append(f'<line x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}" stroke="var(--grid)"/>'
                 f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" fill="var(--muted)">{t}</text>')
    p.append(f'<line x1="{left}" x2="{width - right}" y1="{top + plot_h}" y2="{top + plot_h}" stroke="var(--axis)"/>')
    for ci, cat in enumerate(categories):
        gx = left + slot * ci + (slot - group_w) / 2
        p.append(f'<text x="{left + slot * ci + slot / 2:.1f}" y="{height - 12}" text-anchor="middle" fill="var(--ink2)">{esc(cat)}</text>')
        for si, s in enumerate(series):
            v = s["values"][ci]
            bx = gx + si * (bar_w + 2)
            bh = plot_h * v / vmax
            tip = s["tips"][ci]
            p.append(f'<g class="mark" tabindex="0" data-tip="{esc(tip)}"><rect class="hit" x="{bx - 4:.1f}" y="{top}" width="{bar_w + 8:.1f}" height="{plot_h}" fill="transparent"/>'
                     f'<path class="bar" d="{_col_path(bx, top + plot_h - bh, bar_w, bh)}" fill="{s["color"]}"/>'
                     + (f'<text x="{bx + bar_w / 2:.1f}" y="{top + plot_h - bh - 6:.1f}" text-anchor="middle" fill="var(--ink)" font-weight="600">{v}</text>' if v else "")
                     + "</g>")
    p.append("</svg>")
    legend = "<div class='legend'>" + "".join(f"<span style='--c:{s['color']}'>{esc(s['name'])}</span>" for s in series) + "</div>"
    head = "".join(f"<th class='num'>{esc(s['name'])}</th>" for s in series)
    rows = "".join(f"<tr><td>{esc(c)}</td>" + "".join(f"<td class='num'>{s['values'][i]}</td>" for s in series) + "</tr>" for i, c in enumerate(categories))
    return legend + "".join(p) + f"<details class='tv'><summary>Table view</summary><table><tr><th>{esc(label)}</th>{head}</tr>{rows}</table></details>"


def segmented(w: int, d: int, l: int, tip: str) -> str:
    n = w + d + l
    if not n:
        return ""
    parts = "".join(f'<i class="{c}" style="flex:{v}"></i>' for c, v in (("s1", w), ("s3", d), ("s2", l)) if v)
    return f'<div class="seg" role="img" tabindex="0" aria-label="{esc(tip)}" data-tip="{esc(tip)}">{parts}</div>'


def _check_card(c: dict) -> str:
    det = ""
    if c["details"] or c["criterion"] or c["fix"]:
        items = "".join(f"<li>{esc(x)}</li>" for x in c["details"] if x)
        det = ("<details><summary>How this was judged</summary>"
               + (f"<div class='crit'>{esc(c['criterion'])}</div>" if c["criterion"] else "")
               + (f"<ul>{items}</ul>" if items else "") + "</details>")
    fix = f"<div class='fix'><b>What I'd fix:</b> {esc(c['fix'])}</div>" if c.get("fix") else ""
    return (f"<div class='card chk'><div class='ic {c['status']}' aria-hidden='true'>{STATUS_ICON[c['status']]}</div>"
            f"<div><h3>{esc(c['title'])}<span class='st'>{STATUS_WORD[c['status']].upper()}</span></h3>"
            f"<p>{esc(c['headline'])}</p>{fix}{det}</div></div>")


_MISSING = object()   # R23: a number the older run did not record


def _compare_section(results: dict, previous: dict | None) -> str:
    if not previous:
        return ("<h2>Compared with the previous run</h2><div class='card small'>This is the first saved run, so there is nothing to compare with yet. "
                "Later runs will show here what got better or worse.</div>")
    prev = {c["id"]: c for c in previous["checks"]}
    rows = ""
    for c in results["checks"]:
        pc = prev.get(c["id"])
        if not pc:
            continue
        cls = ""
        if pc["status"] != c["status"]:
            order = {"fail": 0, "na": 1, "warn": 2, "pass": 3}
            cls = "up" if order[c["status"]] > order[pc["status"]] else "down"
        rows += (f"<tr class='{cls}'><td>{esc(c['title'])}</td><td>{esc(STATUS_WORD[pc['status']])}</td>"
                 f"<td class='{cls}'>{esc(STATUS_WORD[c['status']])}</td></tr>")
    m, pm = results["metrics"], previous["metrics"]

    def num(x, f):
        return "not in the older run" if x is _MISSING else "-" if x is None else f(x)

    def deep(src, *keys):
        """R23: a key the older run's file does not have reads as _MISSING; a key it has with no value reads as None."""
        for k in keys:
            if src is None:
                return None
            if not isinstance(src, dict) or k not in src:
                return _MISSING
            src = src[k]
        return src
    mrows = [("Games finished", deep(pm, "completed"), m["completed"], str),
             ("Blunders per game", deep(pm, "blunders_per_game"), m["blunders_per_game"], lambda x: f"{x:.2f}"),
             ("Blunder-free games", deep(pm, "observed_clean"), m["observed_clean"], str),
             ("Average loss, middlegame (cp)", deep(pm, "phase_all", "middlegame", "mean"), m["phase_all"]["middlegame"]["mean"], lambda x: f"{x:.0f}"),
             ("Average loss, endgame (cp)", deep(pm, "phase_all", "endgame", "mean"), m["phase_all"]["endgame"]["mean"], lambda x: f"{x:.0f}")]

    def tilt_gap(x):
        if "tilt" not in x:
            return _MISSING
        t = x.get("tilt") or {}
        return None if t.get("mean") is None or t.get("baseline") is None else t["mean"] - t["baseline"]
    mrows += [("Estimated strength (Stockfish scale)", deep(pm, "strength", "est"), deep(m, "strength", "est"), lambda x: f"{x:.0f}"),
              ("Extra loss while tilted (cp)", tilt_gap(pm), tilt_gap(m), lambda x: f"{x:+.0f}"),
              ("Unplanned big mistakes", deep(pm, "unplanned", "share"), deep(m, "unplanned", "share"), lambda x: f"{x:.1%}"),
              ("Forced mates missed", deep(pm, "mates", "miss_rate"), deep(m, "mates", "miss_rate"), lambda x: f"{x:.1%}"),
              ("Form vs loss correlation", deep(pm, "form_r"), m.get("form_r"), lambda x: f"{x:+.2f}"),
              ("Within-session form correlation", deep(pm, "sessions", "within_r"), deep(m, "sessions", "within_r"), lambda x: f"{x:+.2f}")]
    def share(x):
        if "completed" not in x or "observed_clean" not in x:
            return _MISSING
        return None if not x["completed"] or x["observed_clean"] is None else 1 - x["observed_clean"] / x["completed"]

    mrows += [("Share of games with a blunder", share(pm), share(m), lambda x: f"{x:.0%}"),
              ("Blunder rolls fired per game", deep(pm, "blunder_rolls", "fired_per_game"), deep(m, "blunder_rolls", "fired_per_game"), lambda x: f"{x:.2f}"),
              ("Fired rolls that became blunders", deep(pm, "blunder_rolls", "execution"), deep(m, "blunder_rolls", "execution"), lambda x: f"{x:.0%}"),
              ("Estimated strength (Maia scale)", deep(pm, "strength_maia", "est"), deep(m, "strength_maia", "est"), lambda x: f"{x:.0f}")]
    mt = "".join(f"<tr><td>{esc(a)}</td><td class='num'>{esc(num(b, f))}</td><td class='num'>{esc(num(c, f))}</td></tr>" for a, b, c, f in mrows)
    return (f"<h2>Compared with the previous run</h2><div class='card cmp small'>Previous: {esc(previous['meta']['label'])} ({esc(previous['meta']['started'][:16].replace('T', ' '))}, {previous['meta']['games']} games). "
            f"Green = a check improved, red = it got worse.<table><tr><th>Check</th><th>Before</th><th>Now</th></tr>{rows}</table>"
            f"<table style='margin-top:12px'><tr><th>Number</th><th class='num'>Before</th><th class='num'>Now</th></tr>{mt}</table></div>")


def opponents_text(meta: dict) -> str:
    parts = []
    if meta.get("levels"):
        parts.append(f"Stockfish limited to {', '.join(str(x) for x in meta['levels'])} (Stockfish's own scale)")
    if meta.get("maia_levels"):
        parts.append(f"Maia playing at {', '.join(str(x) for x in meta['maia_levels'])} (human-like opponents)")
    if meta.get("opp_config"):
        parts.append(f"Moodfish ({meta['opp_config']})")
    return " and ".join(parts) or "no opponents"


def render(results: dict, previous: dict | None) -> str:
    meta, m, checks, v = results["meta"], results["metrics"], results["checks"], results["verdict"]
    stren = next((c for c in checks if c["id"] == "strength"), None)

    # ---- headline
    hero = (f"<div class='hero'><div><div class='n'>{v['pass']}</div><div class='l'>checks passed</div></div>"
            f"<div><div class='n'>{v['warn']}</div><div class='l'>warnings</div></div>"
            f"<div><div class='n'>{v['fail']}</div><div class='l'>failed</div></div>"
            + (f"<div><div class='n'>{v['na']}</div><div class='l'>not enough data</div></div>" if v["na"] else "") + "</div>")
    problems = [c for c in checks if c["status"] in ("fail", "warn")]
    broken = any(c["id"] in ("errors", "tests") and c["status"] == "fail" for c in checks)
    if not problems:
        lead_text = "Everything passed."
    else:
        opener = ("Something is broken and needs looking at first. " if broken
                  else "The engine runs cleanly and plays legal moves. ")
        lead_text = (opener + f"{len(problems)} of {len(checks)} checks need attention: "
                     + "; ".join(c["title"].lower() for c in problems) + ".")
    lead = f"<p class='lead'>{esc(lead_text)}</p>"

    # ---- results by opponent
    level_rows = ""
    for x in m["levels"]:
        name = x.get("label") or opponent_label(x.get("opp_kind", "sf"), x["opp_elo"])
        tip = f"vs {name}: {x['win']} won, {x['draw']} drawn, {x['loss']} lost"
        level_rows += (f"<tr><td>{esc(name)}</td><td class='num'>{x['n']}</td><td>{segmented(x['win'], x['draw'], x['loss'], tip)}</td>"
                       f"<td class='num'>{x['win']}</td><td class='num'>{x['draw']}</td><td class='num'>{x['loss']}</td>"
                       f"<td class='num'>{(x['score'] or 0) * 100:.0f}%</td></tr>")
    results_html = (
        "<div class='legend'><span style='--c:var(--s1)'>Won</span><span style='--c:var(--s3)'>Drawn</span><span style='--c:var(--s2)'>Lost</span></div>"
        f"<table><tr><th>Opponent</th><th class='num'>Games</th><th>Split</th><th class='num'>Won</th><th class='num'>Drawn</th><th class='num'>Lost</th><th class='num'>Score</th></tr>{level_rows}</table>")

    # ---- blunders per game (planned vs played)
    rolled_by = {int(k): n for k, n in m["rolled_dist"].items()}
    played_by = {int(k): n for k, n in m["played_dist"].items()}
    top_n = max([*rolled_by, *played_by, 0])
    cats = [str(i) for i in range(0, int(top_n) + 1)]
    rolled = [rolled_by.get(i, 0) for i in range(len(cats))]
    played = [played_by.get(i, 0) for i in range(len(cats))]
    def bl(c):
        return f"{c} blunder" + ("" if str(c) == "1" else "s")
    cols = columns([bl(c) for c in cats], [
        {"name": "Planned at the start of the game", "color": "var(--s1)", "values": rolled,
         "tips": [f"{r} games planned {bl(c)}" for r, c in zip(rolled, cats)]},
        {"name": "Actually played", "color": "var(--s2)", "values": played,
         "tips": [f"{p} games actually played {bl(c)}" for p, c in zip(played, cats)]}],
        "Games by number of blunders")

    # ---- accuracy by phase
    acc_items = [{"label": ph.capitalize(), "value": m["phase_all"][ph]["mean"] or 0,
                  "tip": f"{ph.capitalize()}: average loss {m['phase_all'][ph]['mean'] or 0:.0f} cp over {m['phase_all'][ph]['n']} moves\ntypical (median) {m['phase_all'][ph]['median'] or 0:.0f} cp; {m['phase_all'][ph]['big']} moves cost a pawn or more"}
                 for ph in PHASES]
    acc = hbar(acc_items, lambda x: f"{x:.0f}", "Average loss per move (centipawns; 100 = one pawn)")
    acc_clean = hbar([{"label": ph.capitalize(), "value": m["phase_clean"][ph]["mean"] or 0,
                       "tip": f"{ph.capitalize()} without blunders: {m['phase_clean'][ph]['mean'] or 0:.0f} cp over {m['phase_clean'][ph]['n']} moves"} for ph in PHASES],
                     lambda x: f"{x:.0f}", "Average loss per move, blunders left out (cp)")

    # ---- blunders by phase + tilt
    bphase = hbar([{"label": ph.capitalize(), "value": m["blunder_phase"][ph],
                    "tip": f"{m['blunder_phase'][ph]} blunders in the {ph}"} for ph in PHASES],
                  lambda x: f"{x:.0f}", "Blunders by phase")
    t = m["tilt"]
    tilt_html = ""
    if t["n"] and t["baseline"] is not None:
        tilt_html = hbar([
            {"label": "Normal moves", "value": t["baseline"], "tip": f"Moves outside tilt (same phases): {t['baseline']:.0f} cp average loss"},
            {"label": "While tilted", "value": t["mean"], "tip": f"{t['n']} moves played while tilted: {t['mean']:.0f} cp average loss"}],
            lambda x: f"{x:.0f}", "Average loss per move (cp)", color="var(--s2)")
    else:
        tilt_html = "<p class='small'>No tilted moves were played in this run.</p>"

    # ---- blunder list
    gmap = {g["index"]: g for g in results["games"]}
    blunder_html = ""
    for b in results["blunders"]:
        g = gmap.get(b["game"], {})
        who = (f"Game {b['game']} (Moodfish as {g.get('color', '?')}, vs "
               f"{opponent_label(g.get('opp_kind', 'sf'), g.get('opp_elo', '?'))})")
        blunder_html += (f"<div class='blunder'><b>{esc(who)}, move {b['number']}, {esc(b['phase'] or '?')}.</b> {esc(blunder_story(b, g))}</div>")
    if not blunder_html:
        blunder_html = "<p class='small'>No deliberate blunders were played in this run.</p>"

    # ---- games table
    grows = ""
    for g in results["games"]:
        res = {"win": "Won", "draw": "Drawn", "loss": "Lost"}.get(g.get("result"), "Error")
        avg = "-" if g.get("avg_loss") is None else "%.0f" % g["avg_loss"]
        sess = g.get("session")
        where = "-" if not sess else f"{sess['session_index']}.{sess['game_in_session']}" + (" *" if sess.get("after_break") else "")
        opp_name = opponent_label(g.get("opp_kind", "sf"), g["opp_elo"],
                                  meta.get("opp_config") if g.get("opp_kind") == "moodfish" else None)
        mark = " &dagger;" if g.get("stand_in_moves") else ""   # R4: Maia was not used for some of its moves
        grows += (f"<tr><td class='num'>{g['index']}{mark}</td><td style='white-space:nowrap'>{where}</td><td>{esc(g['color'])}</td><td>{esc(opp_name)}</td><td>{res}</td>"
                  f"<td>{esc(str(g.get('termination', '')))}</td><td class='num'>{(g.get('plies') or 0) // 2}</td>"
                  f"<td class='num'>{g.get('blunders', 0)} / {g.get('budget', '-')}</td><td class='num'>{g.get('book_moves', 0)}</td>"
                  f"<td class='num'>{avg}</td><td class='num'>{g.get('form_elo', '-')}</td></tr>")

    method = (
        "<div class='card small'><ul>"
        f"<li><b>What was played:</b> {meta['games']} games with config {esc(str(meta.get('config')))}, Moodfish against {esc(opponents_text(meta))}, alternating colours, {meta['movetime']} s per Moodfish move.</li>"
        f"<li><b>How moves were graded:</b> a separate Stockfish (the judge) searched every Moodfish position to depth {meta['judge_depth']} and compared the best move with the move played. The difference is the \"loss\", in centipawns (100 = one pawn, capped at 1000). The judge never sees why Moodfish chose its move.</li>"
        "<li><b>Sessions:</b> games are grouped into sittings (about 6 games, drawn at random, with occasional breaks), each with its own temporary session file. Your real Moodfish session file is never touched.</li>"
        "<li><b>Material points:</b> pawn 1, knight 3, bishop 3, rook 5, queen 9.</li>"
        f"<li><b>Small batches are noisy:</b> {meta['games']} games is a smoke test. Brief section 8 asks for 200 games; run <code>python -m moodfish.report --games 200</code> for that.</li>"
        "<li><b>Not measured yet:</b> how human the play feels. That needs the real game data (milestone 3).</li>"
        "<li><b>Credits:</b> Maia-3 by CSSLab, University of Toronto (github.com/CSSLab/maia3); Stockfish by the Stockfish developers. No downloaded game data is used in this report.</li>"
        f"<li><b>Run:</b> {esc(meta['label'])}, engine code version {esc(str(meta.get('commit') or 'unknown'))}{' (with uncommitted changes)' if meta.get('dirty') else ''}, seed {meta['seed']}, {meta['workers']} games at a time, {meta['duration_s'] / 60:.1f} min. {esc(meta.get('note', ''))}</li>"
        "</ul></div>")

    rolls = m.get("blunder_rolls") or {}
    rolls_html = ""
    if rolls:
        items = "".join(f"<li>{esc(line)}</li>" for line in roll_lines(rolls, str(meta.get("config"))))
        rolls_html = f"<h2>Blunder rolls (F2)</h2><div class='card small'><ul>{items}</ul></div>"

    mates_data = m.get("mates") or {}
    mates_table = mates_data.get("table") or []
    mates_html = ""
    if mates_table:
        mrows = ""
        for r in mates_table:
            roll_txt = "-" if r["roll"] is None else ("pass" if r["roll"] else "fail")
            base_txt = "yes" if r["in_base"] else "no"
            mrows += (f"<tr><td>{esc(r['kind'])}</td><td>{roll_txt}</td><td>{base_txt}</td>"
                      f"<td class='num'>{r['count']}</td><td class='num'>{r['mate_kept']}</td><td class='num'>{r['mate_lost']}</td></tr>")
        mates_html = (
            "<h2>Forced mates seen by Moodfish (F1)</h2>"
            "<div class='card small'>"
            "<p class='small'>W5: F1's find roll uses one base (moves with a roll, plus blunders); other seen-mate moves are shown outside it.</p>"
            f"<table><tr><th>Kind</th><th>Find roll</th><th>In W5 base</th><th class='num'>Moves</th><th class='num'>Judge kept mate</th><th class='num'>Judge lost mate</th></tr>{mrows}</table>"
            "</div>"
        )

    later = "".join(f"<tr><td>{esc(x['name'])}</td><td>{esc(x['status'])}</td><td>{esc(x['why'])}</td></tr>"
                    for x in results.get("not_built", []))
    not_built = (f"<h2>Not yet built, so not tested</h2><div class='card'><table><tr><th>Check</th><th>Status</th><th>Why</th></tr>{later}</table></div>"
                 if later else "")

    body = f"""
<div class="wrap">
<h1>Moodfish test report</h1>
<p class="sub">{esc(meta['label'])} &middot; {esc(meta['started'][:16].replace('T', ' '))} &middot; {meta['games']} games</p>
<div class="card">{hero}{lead}</div>

<h2>The checks</h2>
{''.join(_check_card(c) for c in checks)}

<h2>Results by opponent</h2>
<div class="card">{results_html}
<p class="small" style="margin-top:10px">{esc(stren['headline']) if stren else ''}</p></div>

<h2>Blunders per game</h2>
<div class="card"><p class="small">Each game rolls dice at the start for how many blunders it plans. This compares the plan with what really happened.</p>{cols}</div>

<h2>Accuracy by phase</h2>
<div class="card"><p class="small">Lower is better. Average points lost per move compared with the best move.</p>{acc}
<p class="small" style="margin-top:12px">The same, leaving the deliberate blunders out:</p>{acc_clean}</div>

<h2>Where the blunders happened, and tilt</h2>
<div class="card">{bphase}<p class="small" style="margin-top:12px">After a blunder the engine "tilts" and plays worse for a few moves:</p>{tilt_html}</div>

<h2>Every blunder, in plain words</h2>
<div class="card">{blunder_html}</div>

{rolls_html}

{mates_html}

{not_built}

{_compare_section(results, previous)}

<h2>All games</h2>
<div class="card"><div class="scroll"><table><tr><th class="num">#</th><th>Session.game</th><th>Moodfish was</th><th>Opponent</th><th>Result</th><th>Ended by</th><th class="num">Moves</th><th class="num">Blunders (played / planned)</th><th class="num">Book moves</th><th class="num">Avg loss (cp)</th><th class="num">Form (Elo)</th></tr>{grows}</table></div>
<p class="small" style="margin-top:8px">The full games are saved next to this report in games.pgn and can be opened in any chess program. * = this game followed a break. &dagger; = Maia was not used for some of Moodfish's moves in this game (it stopped working and the stand-in played them).</p></div>

<h2>How to read this report</h2>
{method}
</div>
<div id="tip" role="tooltip"></div>"""
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Moodfish test report - {esc(meta['label'])}</title><style>{CSS}</style><script>{THEME_EARLY}</script></head>"
            f"<body class='rep'><button id='theme' type='button' aria-label='Colour theme'></button>{body}<script>{JS}</script><script>{THEME_JS}</script></body></html>")
