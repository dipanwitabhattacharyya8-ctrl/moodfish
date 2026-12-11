"""The review's one-page HTML, in the test report's style (light and dark, no network). R12: every bit of PGN
text goes through html.escape."""

from __future__ import annotations

from html import escape as _esc

import chess

from moodfish.report.page import CSS as REPORT_CSS, JS as REPORT_JS, THEME_EARLY, THEME_JS
from moodfish.review.review import CLASS_ORDER, PATTERN_LABEL, fmt_clock
from moodfish.review import patterns as pat


def esc(x) -> str:
    return _esc("" if x is None else str(x), quote=True)


CSS = REPORT_CSS + """
.cls-blunder{color:var(--critical);font-weight:650}.cls-mistake{color:var(--s2);font-weight:650}
.cls-inaccuracy{color:var(--warning);font-weight:650}.cls-book{color:var(--muted)}
.dot-blunder{fill:var(--critical)}.dot-mistake{fill:var(--s2)}.dot-inaccuracy{fill:var(--warning)}
.km{display:flex;gap:18px;flex-wrap:wrap;align-items:flex-start}.km .txt{flex:1 1 320px;min-width:260px}
.km h3{margin:0 0 6px;font-size:17px}.km .why{margin:6px 0}.km .facts{font-size:13px;color:var(--ink2);margin:6px 0 0}
.board{width:240px;flex:none}.board .l{fill:#ebecd0}.board .d{fill:#779556}.board text.pc{font:28px "Segoe UI Symbol","DejaVu Sans",serif}
.board .w{fill:#fff;stroke:#000;stroke-width:.6px;paint-order:stroke}.board .b{fill:#111}
.board .coord{font:9px system-ui;fill:#555}
.band-most{color:var(--okink)}.band-some{color:var(--s2)}.band-few{color:var(--critical)}
.moves{columns:2 260px;column-gap:24px;font-size:14px}.moves div{break-inside:avoid;padding:1px 0}
.moves .n{display:inline-block;width:34px;color:var(--muted);text-align:right;margin-right:6px}
.moves span.m{display:inline-block;min-width:92px}
.narr{font-style:normal}.src{font-size:12px;color:var(--muted)}
"""


def _board_svg(fen: str, played: str | None, best: str | None, white_bottom: bool) -> str:
    board = chess.Board(fen)
    s = 30
    out = [f"<svg class='board' viewBox='0 0 {8 * s} {8 * s}' role='img' aria-label='Board before the move'>"]
    glyph = {"p": "♟", "n": "♞", "b": "♝", "r": "♜", "q": "♛", "k": "♚"}

    def xy(sq):
        f, r = chess.square_file(sq), chess.square_rank(sq)
        if white_bottom:
            return f * s, (7 - r) * s
        return (7 - f) * s, r * s

    for sq in chess.SQUARES:
        x, y = xy(sq)
        light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
        out.append(f"<rect x='{x}' y='{y}' width='{s}' height='{s}' class='{'l' if light else 'd'}'/>")
    for sq, p in board.piece_map().items():
        x, y = xy(sq)
        out.append(f"<text class='pc {'w' if p.color else 'b'}' x='{x + s / 2}' y='{y + s * 0.8}' "
                   f"text-anchor='middle'>{glyph[p.symbol().lower()]}</text>")
    defs = ("<defs><marker id='ah-r' viewBox='0 0 10 10' refX='5' refY='5' markerWidth='3' markerHeight='3' orient='auto'>"
            "<path d='M0,0L10,5L0,10z' fill='#d03b3b'/></marker><marker id='ah-g' viewBox='0 0 10 10' refX='5' refY='5' "
            "markerWidth='3' markerHeight='3' orient='auto'><path d='M0,0L10,5L0,10z' fill='#0ca30c'/></marker></defs>")
    out.append(defs)
    for uci, colour, mk in ((best, "#0ca30c", "ah-g"), (played, "#d03b3b", "ah-r")):
        if not uci:
            continue
        m = chess.Move.from_uci(uci)
        x1, y1 = xy(m.from_square)
        x2, y2 = xy(m.to_square)
        out.append(f"<line x1='{x1 + s / 2}' y1='{y1 + s / 2}' x2='{x2 + s / 2}' y2='{y2 + s / 2}' stroke='{colour}' "
                   f"stroke-width='5' stroke-opacity='.8' marker-end='url(#{mk})'/>")
    out.append("</svg>")
    return "".join(out)


def _chart(review: dict) -> str:
    wins = review["white_wins"]
    n = len(wins) - 1
    W, H, L, T = 860, 200, 36, 10
    iw, ih = W - L - 10, H - T - 24
    if n < 1:
        return ""

    def x(i):
        return L + iw * i / n

    def y(v):
        return T + ih * (1 - v / 100)

    pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(wins))
    area = f"{x(0):.1f},{y(50):.1f} " + pts + f" {x(n):.1f},{y(50):.1f}"
    out = [f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='White win percent over the game'>"]
    for v in (0, 50, 100):
        out.append(f"<line x1='{L}' x2='{L + iw}' y1='{y(v)}' y2='{y(v)}' stroke='var(--grid)'/>"
                   f"<text x='{L - 6}' y='{y(v) + 4}' text-anchor='end' fill='var(--ink2)'>{v}%</text>")
    out.append(f"<polygon points='{area}' fill='var(--s1)' fill-opacity='.12'/>")
    out.append(f"<polyline points='{pts}' fill='none' stroke='var(--s1)' stroke-width='2'/>")
    for m in review["moves"]:
        if m["class"] in CLASS_ORDER:
            i = m["ply"] + 1
            tip = (f"{m['number']}{'.' if m['colour'] == 'white' else '...'} {m['san']}: {m['class']}\n"
                   f"{m['colour'].capitalize()}'s win% {m['win_before']} → {m['win_after']}")
            out.append(f"<g class='mark' tabindex='0' data-tip='{esc(tip)}'><circle class='dot-{m['class']}' "
                       f"cx='{x(i):.1f}' cy='{y(wins[i]):.1f}' r='4.5'/></g>")
    step = max(1, n // 10)
    for i in range(0, n + 1, step * 2 if n > 40 else step):
        out.append(f"<text x='{x(i):.1f}' y='{H - 6}' text-anchor='middle' fill='var(--ink2)'>{(i + 1) // 2 or ''}</text>")
    out.append("</svg>")
    return "".join(out)


def _key_card(m: dict, review: dict) -> str:
    white_bottom = m["colour"] == "white"
    board = _board_svg(m["fen"], m["uci"], m["best_uci"] if m["best_uci"] != m["uci"] else None, white_bottom)
    f = m["facts"]
    text = m.get("narration") or m["plain"]
    src = "Narrator (checked)" if m.get("narration") else "Plain sentence"
    p = m.get("pattern")
    pills = f"<span class='pill cls-{esc(m['class'])}'>{esc(m['class'])}</span>"
    if p:
        pills += f" <span class='pill'>{esc(PATTERN_LABEL[pat.family(p['name'])])}</span>"
    if m.get("find"):
        fd = m["find"]
        pills += f" <span class='pill band-{fd['band']}'>{esc(fd['band_text'])} ({fd['pct']}%)</span>"
    facts = [f"Win% {f['win_before']} → {f['win_after']} (drop {m['drop']})"]
    if f["best"]:
        facts.append(f"Best: {f['best']}" + (f" · {f['best_line']}" if f["best_line"] else ""))
    if f["after_line"]:
        facts.append(f"After the move: {f['after_line']}")
    if m.get("clock_left_s") is not None:
        facts.append(f"Clock: {fmt_clock(m['clock_left_s'])} left"
                     + (f", took {m['clock_spent_s']:.1f} s" if m.get("clock_spent_s") is not None else ""))
    return (f"<div class='card' id='ply-{m['ply']}'><div class='km'>{board}<div class='txt'><h3>{esc(f['move_label'])} "
            f"<span class='small'>({esc(review['players'][m['colour']]['name'])})</span></h3>{pills}"
            f"<p class='why narr'>{esc(text)}</p><p class='src'>{src}</p>"
            f"<p class='facts'>{'<br>'.join(esc(x) for x in facts)}</p></div></div></div>")


def _why_lost(review: dict) -> str:
    """The optional 'Why Moodfish lost' section; empty unless the review was given Moodfish's decision log."""
    w = review.get("why_lost")
    if not w:
        return ""
    if not w.get("found"):
        return f"<h2>Why Moodfish lost</h2><div class='card small'><p>{esc(w.get('note', ''))}</p></div>"
    rows = []
    for it in w["items"]:
        text = esc(it["text"])
        if it.get("key_moment"):
            text += f" <a href='#ply-{it['ply']}'>See the key moment</a>"
        rows.append(f"<li>{text}</li>")
    body = f"<ul>{''.join(rows)}</ul>" if rows else "<p>Its log shows no dice rolls, slips, misclicks or tilt this game.</p>"
    notes = "".join(f"<p class='small'>{esc(n)}</p>" for n in w.get("notes", []))
    return f"<h2>{esc(w['title'])}</h2><div class='card'>{body}{notes}</div>"


def _known(value) -> bool:
    """A PGN value that says something: not empty and not only the unknown marks '?', '-' and '.'."""
    return bool(value) and not set(str(value).strip()) <= set("?-.")


def render(review: dict) -> str:
    h = review["headers"]
    pl = review["players"]
    title = f"{pl['white']['name']} vs {pl['black']['name']}"
    opening = review["opening"]
    eco = opening.get("eco") if _known(opening.get("eco")) else None
    op_text = (f"{eco + ' ' if eco else ''}{opening['name']}" if opening.get("name") else "Opening not on the list")
    date = h.get("Date") if _known(h.get("Date")) and not str(h.get("Date")).startswith("????") else None
    tc = h.get("TimeControl") if _known(h.get("TimeControl")) else None
    sub = [op_text, date, tc and f"Time control {tc}",
           f"Result {review['result']}" + (f" ({review['termination']})" if review.get("termination") else "")]
    sub_html = " &middot; ".join(esc(s) for s in sub if s)   # R50: only unknown values are left out

    hero = []
    for c in ("white", "black"):
        s = review["summary"][c]
        p = pl[c]
        acc = f"{s['accuracy']:.0f}" if s["accuracy"] is not None else "–"
        elo = f" · PGN rating {p['pgn_elo']} (not converted)" if p.get("pgn_elo") else ""
        hero.append(f"<div><div class='n'>{acc}</div><div class='l'>{esc(c.capitalize())}: {esc(p['name'])} accuracy<br>"
                    f"Rated {p['rating']} on {esc(p['scale'])} — {esc(p['source'])}{esc(elo)}</div></div>")

    rows = []
    for c in ("white", "black"):
        s = review["summary"][c]
        b = review["findability_bands"][c]
        rows.append(f"<tr><td>{esc(pl[c]['name'])}</td><td class='num'>{s['book']}</td>"
                    f"<td class='num cls-inaccuracy'>{s['inaccuracy']}</td><td class='num cls-mistake'>{s['mistake']}</td>"
                    f"<td class='num cls-blunder'>{s['blunder']}</td><td class='num'>{len(review['key_moments'][c])}</td>"
                    f"<td class='num band-most'>{b['most']}</td><td class='num band-some'>{b['some']}</td>"
                    f"<td class='num band-few'>{b['few']}</td></tr>")
    table = ("<div class='scroll'><table><tr><th>Player</th><th class='num'>Book</th><th class='num'>Inaccuracies</th>"
             "<th class='num'>Mistakes</th><th class='num'>Blunders</th><th class='num'>Key moments</th>"
             "<th class='num'>Most find it</th><th class='num'>Some do</th><th class='num'>Few do</th></tr>"
             + "".join(rows) + "</table></div>")

    key_plies = sorted(p for c in review["key_moments"] for p in review["key_moments"][c])
    cards = "".join(_key_card(review["moves"][p], review) for p in key_plies) or \
        "<div class='card'><p>No inaccuracies, mistakes or blunders after the opening book.</p></div>"

    mv = []
    for m in review["moves"]:
        if m["colour"] == "white" or not mv:
            if m["colour"] == "black":
                mv.append(f"<div><span class='n'>{m['number']}.</span><span class='m'>…</span>")
            else:
                mv.append(f"<div><span class='n'>{m['number']}.</span>")
        cls = m["class"]
        mark = {"blunder": "??", "mistake": "?", "inaccuracy": "?!"}.get(cls, "")
        tip = f"{m['colour'].capitalize()} win% {m['win_before']} → {m['win_after']}"
        if m["best"] and cls in CLASS_ORDER:
            tip += f"\nBest: {m['best']}"
        if m.get("clock_left_s") is not None:
            tip += f"\nClock: {fmt_clock(m['clock_left_s'])}"
        mv.append(f"<span class='m mark cls-{esc(cls) if cls else 'none'}' tabindex='0' data-tip='{esc(tip)}'>"
                  f"{esc(m['san'])}{mark}</span>")
        if m["colour"] == "black":
            mv.append("</div>")
    if mv and not mv[-1].endswith("</div>"):
        mv.append("</div>")

    narr = review.get("narrator") or {}
    narr_line = ("The key moments are written by the local narrator, and every move, square, number, class and pattern "
                 "in them is filled in by the code and checked." if narr.get("used") else
                 "The key moments use the code's plain sentences" + (f" ({esc(narr.get('reason'))})" if narr.get("reason") else "") + ".")
    method = (
        "<div class='card small'><ul>"
        f"<li>Stockfish searches every position to depth {review['depth']}. A move's class comes from the drop in the mover's "
        "win% (Lichess's formula): inaccuracy at 5 points, mistake at 10, blunder at 15. Moves still in known opening lines "
        "(the blended book or the opening-name list) are book and aren't classed. Stockfish's own first choice is never classed.</li>"
        "<li>Accuracy is Lichess's 0-100 accuracy score.</li>"
        "<li>A pattern (a piece left hanging, a free piece missed, a fork, a pin or skewer, a missed mate, walking into mate) is "
        "named only when Stockfish's line confirms it: the material really changes hands, or the mate is real.</li>"
        "<li>Key moments: up to 5 per player, biggest drops first, at least 3 moves apart.</li>"
        "<li>“Most / some / few find it”: Maia, a model of human play, at the player's rating: its total chance of playing a move "
        "that isn't an inaccuracy (50% or more: most; 20-50%: some; under 20%: few).</li>"
        f"<li>{narr_line}</li>"
        f"<li>This review took {review['timing']['total_s']:.0f} s. Everything on this page is also in the JSON file next to it.</li>"
        "</ul></div>")

    body = f"""
<div class="wrap">
<h1>Game review: {esc(title)}</h1>
<p class="sub">{sub_html}</p>
<div class="card"><div class="hero">{''.join(hero)}</div></div>
<h2>White's winning chances</h2>
<div class="card"><div class="legend"><span style="--c:var(--critical)">Blunder</span><span style="--c:var(--s2)">Mistake</span><span style="--c:var(--warning)">Inaccuracy</span></div>{_chart(review)}</div>
<h2>Summary</h2>
<div class="card">{table}</div>
{_why_lost(review)}
<h2>Key moments</h2>
{cards}
<h2>All moves</h2>
<div class="card"><div class="moves">{''.join(mv)}</div>
<p class="small" style="margin-top:8px">?! inaccuracy, ? mistake, ?? blunder; grey moves are book.</p></div>
<h2>How to read this review</h2>
{method}
</div>
<div id="tip" role="tooltip"></div>"""
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Game review - {esc(title)}</title><style>{CSS}</style><script>{THEME_EARLY}</script></head>"
            f"<body class='rep'><button id='theme' type='button' aria-label='Colour theme'></button>{body}"
            f"<script>{REPORT_JS}</script><script>{THEME_JS}</script></body></html>")
