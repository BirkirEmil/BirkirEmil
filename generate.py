#!/usr/bin/env python3
"""Builds an animated pixel-grid GitHub profile README.

Writes SVG cards into ./assets and a README.md that links to them.
Live data comes from GitHub; if GitHub can't be reached, values from the
original design are used so the script never fails.

Everything you are likely to change is in the SETTINGS block just below.
Env vars: PROFILE_USER, PROFILE_THEME, GH_TOKEN / GITHUB_TOKEN (optional).
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import random
import re
import textwrap
import urllib.request
from datetime import date, timedelta
from html import escape
from pathlib import Path

# ===================================================================== SETTINGS
USER = os.environ.get("PROFILE_USER", "BirkirEmil")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
THEME = os.environ.get("PROFILE_THEME", "purple")  # "purple" or "green"

# Name shown in the big pixel lettering and the terminal prompt. Letters available:
# b i r k m e l and "_" (more can be added to GLYPHS). Links and @handle still use your real username.
DISPLAY_NAME = "birkir_emil"

TITLE = "Python developer"
LOCATION = "Iceland"
BIO = "Currently a University student in CS at RU with a BSc in psychology"
BIO_MAX = 63  # characters shown in the git-log line before "..."

# ---- which repositories appear under "Projects" ----------------------------
# 1) Put exact repo names here to choose them yourself (order is kept):
#        FEATURED_REPOS = ["home_library", "home_tank_tracker"]
#    Leave it empty to let the script pick.
FEATURED_REPOS: list[str] = []
# 2) When FEATURED_REPOS is empty: use the repos you pinned on your GitHub
#    profile (if there are any), otherwise your most recently pushed ones.
USE_PINNED = True
EXCLUDE_REPOS: list[str] = []   # names that must never be shown
MAX_REPOS = 4                   # how many project cards to draw

# Optional link buttons under the projects, e.g. [("Portfolio", "https://...")]
LINKS: list[tuple[str, str]] = []

OUT = Path("assets")
LOOP = 18.0  # seconds for one build-in / hold / dissolve-out cycle

# ======================================================================== THEME
PALETTES = {
    "green": dict(card="#0f1a14", border="#1a2b21", inner="#0b130f",
                  lv=["#12261b", "#0e4429", "#006d32", "#26a641", "#39d353"],
                  txt="#e6f0ea", muted="#6f8c7c", accent="#3fb950", dim="#3d7a52",
                  streak="#9be9a8", langs=["#39d353", "#2dd4bf", "#a3e635", "#60a5fa", "#6f8c7c"]),
    "purple": dict(card="#150f1f", border="#2a1d3d", inner="#100b18",
                   lv=["#241a36", "#3b2a66", "#5b3fa0", "#8250df", "#b48cff"],
                   txt="#efe9f7", muted="#8f7ea8", accent="#a371f7", dim="#6b4fa8",
                   streak="#d2b8ff", langs=["#b48cff", "#f778ba", "#79c0ff", "#ffa657", "#8f7ea8"]),
}
P = PALETTES[THEME]
CARD, BORDER, INNER = P["card"], P["border"], P["inner"]
LV = P["lv"]
TXT, MUTED, GREEN, DIM = P["txt"], P["muted"], P["accent"], P["dim"]
STREAK = P["streak"]
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
LANG_COLORS = P["langs"]
DOT_COLORS = {"Python": "#3572A5", "JavaScript": "#f1e05a", "TypeScript": "#3178c6",
              "Java": "#b07219", "C#": "#178600", "C++": "#f34b7d", "HTML": "#e34c26"}


def pct(t: float) -> float:
    return t / LOOP * 100


L = LOOP
BASE_CSS = f"""
text{{fill:{TXT};font-size:13px}}
.m{{fill:{MUTED}}} .g{{fill:{GREEN}}} .d{{fill:{DIM}}} .b{{font-weight:700}}
.p,.pt,.ps{{transform-box:fill-box;transform-origin:center}}
@keyframes tw{{0%,100%{{opacity:.4}}50%{{opacity:1}}}}
@keyframes sweep{{0%,100%{{opacity:1}}18%{{opacity:.22}}38%{{opacity:1}}}}
@keyframes blink{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}
@keyframes flow{{to{{stroke-dashoffset:-16}}}}
@keyframes pix{{0%{{transform:scale(0)}}2.5%{{transform:scale(1)}}80%{{transform:scale(1)}}88%{{transform:scale(0)}}100%{{transform:scale(0)}}}}
@keyframes txt{{0%{{opacity:0}}2.5%{{opacity:1}}80%{{opacity:1}}88%{{opacity:0}}100%{{opacity:0}}}}
@keyframes typ{{0%{{clip-path:inset(0 100% 0 0)}}6%{{clip-path:inset(0 0 0 0)}}80%{{clip-path:inset(0 0 0 0)}}88%{{clip-path:inset(0 100% 0 0)}}100%{{clip-path:inset(0 100% 0 0)}}}}
@keyframes fk{{0%{{opacity:1}}30%{{opacity:0}}55%{{opacity:1}}75%{{opacity:0}}100%{{opacity:1}}}}
.p{{animation:pix {L}s linear infinite both}}
.pt{{animation:pix {L}s linear infinite both,tw 3s ease-in-out infinite}}
.ps{{animation:pix {L}s linear infinite both,sweep 3.2s ease-in-out infinite}}
.tw{{animation:tw 3s ease-in-out infinite}}
.sw{{animation:sweep 3.2s ease-in-out infinite}}
.bl{{animation:blink 1.1s steps(1) infinite}}
.fl{{stroke-dasharray:4 4;animation:flow .8s linear infinite}}
.t{{animation:txt {L}s linear infinite both}}
.ty{{animation:typ {L}s linear infinite both}}
.nz{{animation:fk .5s steps(1) infinite}}
"""

# Start offset (seconds) of each card, so the page builds top to bottom.
OFF = dict(header=0.0, about=0.5, stats=0.9, contrib=1.3, projects=1.7, repo=2.0, footer=2.6)
OFFSET = 0.0


def set_off(name: str) -> None:
    global OFFSET
    OFFSET = OFF.get(name, 0.0)


# ------------------------------------------------------------- fallbacks ---
FALLBACK_REPOS = [
    dict(name="home_tank_tracker", url=f"https://github.com/{USER}/home_tank_tracker",
         desc="This is a little project that will enable me to better watch over the health and well being of my...",
         lang="Python", stars=1),
    dict(name="home_library", url=f"https://github.com/{USER}/home_library",
         desc="This primitive and ugly thing is what I use to keep track of all my books and those I have loaned out...",
         lang="Python", stars=1),
    dict(name="HR_Semester_Project_1", url=f"https://github.com/{USER}/HR_Semester_Project_1",
         desc="This is my private continuation of the Library system semester project from my University. This...",
         lang="Python", stars=1),
]


# ---------------------------------------------------------------- helpers --
def http(url: str, data: bytes | None = None, headers: dict | None = None) -> bytes:
    h = {"User-Agent": "profile-readme-generator"}
    if TOKEN and "api.github.com" in url:
        h["Authorization"] = f"bearer {TOKEN}"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def mix(a: str, b: str, t: float) -> str:
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def ramp(t: float) -> str:
    pos = max(0.0, min(1.0, t)) * 4
    i = min(int(pos), 3)
    return mix(LV[i], LV[i + 1], pos - i)


def clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n].rstrip() + "..."


def R(x, y, s, fill, rx=1.5, extra="", pop=None, tw=None, sw=None):
    """A square cell. pop = pixel build-in delay, tw = twinkle phase, sw = sweep phase."""
    classes, delays = [], []
    if pop is not None:
        classes.append("pt" if tw is not None else "ps" if sw is not None else "p")
        delays.append(pop + OFFSET)
        if tw is not None:
            delays.append(tw)
        elif sw is not None:
            delays.append(sw)
    elif tw is not None:
        classes.append("tw")
        delays.append(tw)
    elif sw is not None:
        classes.append("sw")
        delays.append(sw)
    c = f' class="{" ".join(classes)}"' if classes else ""
    d = f' style="animation-delay:{",".join(f"{v:.2f}s" for v in delays)}"' if delays else ""
    return (f'<rect{c}{d} x="{x:g}" y="{y:g}" width="{s:g}" height="{s:g}" '
            f'rx="{rx}" fill="{fill}"{extra}/>')


def T(x, y, s, cls="", size=None, anchor=None, fade=None, typ=None):
    """Text. fade = fade-in delay; typ = (delay, characters) typed on like a terminal."""
    classes = [cls] if cls else []
    st = []
    if size:
        st.append(f"font-size:{size}px")
    if fade is not None:
        classes.append("t")
        st.append(f"animation-delay:{fade + OFFSET:.2f}s")
    elif typ is not None:
        classes.append("ty")
        st.append(f"animation-delay:{typ[0] + OFFSET:.2f}s")
        st.append(f"animation-timing-function:steps({max(typ[1], 1)},end)")
    c = f' class="{" ".join(classes)}"' if classes else ""
    st = f' style="{";".join(st)}"' if st else ""
    a = f' text-anchor="{anchor}"' if anchor else ""
    return f'<text x="{x:g}" y="{y:g}"{c}{st}{a}>{escape(s)}</text>'


def G(inner: str, fade: float) -> str:
    """A group that fades in/out with the rest of the card."""
    return f'<g class="t" style="animation-delay:{fade + OFFSET:.2f}s">{inner}</g>'


def logo(x, y, d=0.0):
    cells = [(1, 0, 2), (2, 0, 3), (0, 1, 3), (1, 1, 4), (2, 1, 3), (0, 2, 2), (1, 2, 3), (2, 2, 4)]
    return "".join(R(x + cx * 6, y + cy * 6, 4.5, LV[lv], 1, pop=d + (cx + cy) * 0.08, tw=(cx + cy) * 0.4)
                   for cx, cy, lv in cells)


def card(x, y, w, h, fill=CARD):
    return (f'<rect x="{x + .5:g}" y="{y + .5:g}" width="{w - 1:g}" height="{h - 1:g}" '
            f'rx="10" fill="{fill}" stroke="{BORDER}"/>')


def svg(w, h, body, outer=True, css=""):
    frame = card(0, 0, w, h) if outer else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" font-family="{FONT}"><style>{BASE_CSS}{css}</style>'
            f'{frame}{"".join(body)}</svg>')


def title(x, y, name, sub, d=0.0):
    return [logo(x, y - 12, d), T(x + 22, y, name, "b", 14, fade=d + 0.1),
            T(x + 30 + len(name) * 8.6, y, sub, "m", 11, typ=(d + 0.3, len(sub)))]


def rng(a, b):
    if not a:
        return "-"
    if a.year == b.year:
        return f"{a:%b} {a.day} - {b:%b} {b.day}, {b.year}"
    return f"{a:%b} {a.day}, {a.year} - {b:%b} {b.day}, {b.year}"


# ------------------------------------------------------------------- data --
def get_repos():
    try:
        data = json.loads(http(f"https://api.github.com/users/{USER}/repos?per_page=100&sort=pushed"))
        rs = [r for r in data if not r["fork"]]
        if not rs:
            return None
        return [dict(name=r["name"], url=r["html_url"], desc=r["description"] or "",
                     lang=r["language"] or "", stars=r["stargazers_count"]) for r in rs]
    except Exception:
        return None


def get_pinned():
    if not TOKEN:
        return []
    try:
        q = ("query($u:String!){user(login:$u){pinnedItems(first:6,types:REPOSITORY)"
             "{nodes{... on Repository{name}}}}}")
        raw = http("https://api.github.com/graphql",
                   data=json.dumps({"query": q, "variables": {"u": USER}}).encode(),
                   headers={"Content-Type": "application/json"})
        nodes = json.loads(raw)["data"]["user"]["pinnedItems"]["nodes"]
        return [n["name"] for n in nodes if n]
    except Exception:
        return []


def usable(repos):
    skip = {USER.lower()} | {x.lower() for x in EXCLUDE_REPOS}
    return [r for r in repos if r["name"].lower() not in skip]


def pick_repos(repos):
    """Applies the 'which repos are shown' settings."""
    by_name = {r["name"].lower(): r for r in repos}
    if FEATURED_REPOS:
        chosen = [by_name[n.lower()] for n in FEATURED_REPOS if n.lower() in by_name]
        if chosen:
            return chosen[:MAX_REPOS]
        print("warning: none of FEATURED_REPOS were found among your public repos; using automatic pick")
    if USE_PINNED:
        chosen = [by_name[n.lower()] for n in get_pinned() if n.lower() in by_name]
        if chosen:
            return chosen[:MAX_REPOS]
    return repos[:MAX_REPOS]


def get_calendar():
    try:
        html = http(f"https://github.com/users/{USER}/contributions").decode()
        tips = {m.group(1): m.group(2) for m in
                re.finditer(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>([^<]*)</tool-tip>', html)}
        days = {}
        for tag in re.findall(r'<td[^>]*data-date="[^"]*"[^>]*>', html):
            d = date.fromisoformat(re.search(r'data-date="([^"]+)"', tag).group(1))
            lv = int(re.search(r'data-level="(\d)"', tag).group(1))
            i = re.search(r'\bid="([^"]+)"', tag)
            n = re.match(r"(\d+)", tips.get(i.group(1), "") if i else "")
            days[d] = (lv, int(n.group(1)) if n else (1 if lv else 0))
        days = {d: v for d, v in days.items() if d <= date.today()}
        return days or None
    except Exception:
        return None


def synthetic_calendar():
    end = date.today()
    days, d = {}, end - timedelta(days=364)
    while d <= end:
        days[d] = (0, 0)
        d += timedelta(days=1)
    for a, b in [(date(2026, 11, 30), date(2026, 12, 11)), (date(2026, 12, 25), date(2026, 12, 26))]:
        d = a
        while d <= b:
            if d in days:
                days[d] = (3 + d.day % 2, 20 + d.day % 7)
            d += timedelta(days=1)
    return days


def get_stats(repos):
    s = dict(commits=464, prs=0, issues=6)
    s["stars"] = sum(r["stars"] for r in repos)
    s["repos"] = len(repos)
    if TOKEN:
        try:
            q = ("query($u:String!){user(login:$u){contributionsCollection{totalCommitContributions "
                 "totalPullRequestContributions totalIssueContributions}}}")
            raw = http("https://api.github.com/graphql",
                       data=json.dumps({"query": q, "variables": {"u": USER}}).encode(),
                       headers={"Content-Type": "application/json"})
            c = json.loads(raw)["data"]["user"]["contributionsCollection"]
            s.update(commits=c["totalCommitContributions"], prs=c["totalPullRequestContributions"],
                     issues=c["totalIssueContributions"])
        except Exception:
            pass
    return s


def streaks(days):
    ds = sorted(days)
    act = {d for d in ds if days[d][1] > 0}
    best, start, prev = (0, None, None), None, None
    for d in ds:
        if d in act:
            if start is None or (d - prev).days != 1:
                start = d
            ln = (d - start).days + 1
            if ln > best[0]:
                best = (ln, start, d)
            prev = d
    last = ds[-1]
    e = last if last in act else last - timedelta(days=1)
    cur = (0, None, None)
    if e in act:
        s = e
        while s - timedelta(days=1) in act:
            s -= timedelta(days=1)
        cur = ((e - s).days + 1, s, e)
    return best, cur


def avatar_grid(n=24):
    try:
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(http(f"https://github.com/{USER}.png?size=96"))).convert("L")
        im = ImageOps.autocontrast(im.resize((n, n), Image.LANCZOS), cutoff=2)
        px = list(im.getdata())
        return [[min(4, int((px[r * n + c] / 255) ** 1.15 * 5)) for c in range(n)] for r in range(n)]
    except Exception:
        seed = hashlib.sha1(USER.encode()).digest()
        g = [[0] * n for _ in range(n)]
        for r in range(n):
            for c in range(n // 2):
                v = seed[(r * 7 + c) % len(seed)] % 5
                g[r][c] = g[r][n - 1 - c] = v if (r > 3 and r < n - 3 and c > 2) else 0
        return g


# ---------------------------------------------------------- pixel lettering -
GLYPHS = {
    "b": ["X....", "X....", "XXXX.", "X...X", "X...X", "X...X", "XXXX."],
    "i": ["..X..", ".....", ".XX..", "..X..", "..X..", "..X..", ".XXX."],
    "r": [".....", ".....", "X.XX.", "XX..X", "X....", "X....", "X...."],
    "k": ["X....", "X....", "X..X.", "X.X..", "XX...", "X.X..", "X..X."],
    "m": [".....", ".....", "XX.X.", "X.X.X", "X.X.X", "X.X.X", "X.X.X"],
    "e": [".....", ".....", ".XXX.", "X...X", "XXXXX", "X....", ".XXXX"],
    "l": [".XX..", "..X..", "..X..", "..X..", "..X..", "..X..", ".XXX."],
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "XXXXX"],
}
BLANK = ["....."] * 7


def pixel_name(text, x, y, pitch, rnd):
    """Pixel lettering that scrambles like static, then resolves left to right."""
    cell = pitch - 1
    body, css = [], ""
    for k, ch in enumerate(text):
        t_k = 1.0 + k * 0.26                       # moment letter k locks in
        a, e = pct(0.5 + OFFSET), pct(t_k + OFFSET)
        css += (f"@keyframes ng{k}{{0%{{opacity:0}}{a:.3f}%{{opacity:0}}{a + .001:.3f}%{{opacity:1}}"
                f"{e:.3f}%{{opacity:1}}{e + .001:.3f}%{{opacity:0}}100%{{opacity:0}}}}"
                f".ng{k}{{animation:ng{k} {L}s linear infinite}}")
        noise = []
        for r in range(7):
            for c in range(5):
                fill = LV[2 + rnd.randrange(3)]
                dur, neg = 0.25 + rnd.random() * 0.45, rnd.random()
                noise.append(f'<rect class="nz" style="animation-duration:{dur:.2f}s;animation-delay:-{neg:.2f}s" '
                             f'x="{x + (k * 6 + c) * pitch:g}" y="{y + r * pitch:g}" width="{cell:g}" '
                             f'height="{cell:g}" rx="1.5" fill="{fill}"/>')
        for r, row in enumerate(GLYPHS.get(ch, BLANK)):
            for c, v in enumerate(row):
                cx, cy = x + (k * 6 + c) * pitch, y + r * pitch
                if v == "X":
                    lit = LV[4] if (r + c + k) % 3 else LV[3]
                    body.append(R(cx, cy, cell, lit, pop=t_k + c * 0.012 + r * 0.006,
                                  tw=((k * 6 + c) * 0.07) % 3))
                else:
                    body.append(R(cx, cy, cell, LV[0], pop=0.3 + k * 0.03))
        body.append(f'<g class="ng{k}">{"".join(noise)}</g>')
    return body, css


# ------------------------------------------------------------------ cards ---
def header_svg(grid):
    w, h, x0 = 840, 264, 264
    rnd = random.Random(3)
    b = []
    n = len(grid)
    c0 = (n - 1) / 2
    for r, row in enumerate(grid):
        for c, lv in enumerate(row):
            dist = math.hypot(r - c0, c - c0)
            hot = lv >= 3
            b.append(R(24 + c * 9, 24 + r * 9, 8, LV[lv], pop=0.25 + dist * 0.09 + rnd.random() * 0.35,
                       tw=(((r * 5 + c * 3) % 30) / 10) if hot else None))
    name = (DISPLAY_NAME or USER).lower()
    prompt = f"~/{name} $ whoami"
    b.append(T(x0, 50, prompt, "m", 12, typ=(0.2, len(prompt))))
    b.append(G(f'<rect class="bl" x="{x0 + 8 + 7.3 * len(prompt):g}" y="40" width="7" height="13" '
               f'rx="1" fill="{GREEN}"/>', 1.4))
    pitch = min(9, (w - 24 - x0) / (len(name) * 6))
    cells, css = pixel_name(name, x0, 62, pitch, rnd)
    b += cells
    yl = 62 + 7 * pitch + 16
    b.append(T(746, yl, "Less", "m", 9, "end", fade=3.6))
    b += [R(750 + i * 8, yl - 8, 6, LV[i], rx=1, pop=3.6 + i * 0.06) for i in range(5)]
    b.append(T(794, yl, "More", "m", 9, fade=3.6))
    b.append(T(x0, 182, TITLE, "b", 24, fade=2.2))
    b.append(G(f'<circle cx="{x0 + 6}" cy="203" r="5" fill="none" stroke="{GREEN}" stroke-width="1.5"/>'
               f'<circle cx="{x0 + 6}" cy="203" r="1.6" fill="{GREEN}"/>', 2.6))
    b.append(T(x0 + 20, 208, LOCATION, "", 14, fade=2.6))
    b.append(T(x0, 238, f"@{USER.lower()}", "g", 12, fade=3.0))
    return svg(w, h, b, css=css)


def about_svg(cur, best, total):
    w, h = 840, 228
    b = title(24, 32, "About", "git log --graph")
    b.append(f'<rect x="16.5" y="48.5" width="807" height="163" rx="6" fill="{INNER}" stroke="{BORDER}"/>')
    b.append(T(32, 74, "$ git", "d", 12, fade=0.6))
    cmd = "log --graph --oneline --decorate"
    b.append(T(72, 74, cmd, "m", 12, typ=(0.9, len(cmd))))
    rows = [(BIO if len(BIO) <= BIO_MAX else BIO[:BIO_MAX] + "...", "now", True),
            ("Writing Python", str(date.today().year), False),
            (f"{total} contributions in the last year", "last 12 months", False),
            (f"Longest streak: {best} days", str(date.today().year), False)]
    ys = [106, 134, 162, 190]
    b.append(G(f'<line class="fl" x1="36.5" y1="{ys[0]}" x2="36.5" y2="{ys[-1]}" '
               f'stroke="{LV[3]}" stroke-width="2"/>', 2.1))
    for i, ((msg, when, head), y) in enumerate(zip(rows, ys)):
        sha = hashlib.sha1(msg.encode()).hexdigest()[:7]
        d = 2.1 + i * 0.45
        node = R(31, y - 5, 11, LV[4] if head else LV[3], 2, pop=d, tw=0 if head else None)
        deco = '<tspan class="g b">(HEAD -> main)</tspan> ' if head else ""
        text = (f'<text class="t" style="animation-delay:{d + OFFSET:.2f}s" x="56" y="{y + 4}">'
                f'<tspan class="d">{sha}</tspan> {deco}{escape(msg)}</text>')
        b += [node, text, T(808, y + 4, when, "m", 11, "end", fade=d + 0.15)]
    return svg(w, h, b)


def waffle_counts(langs):
    tot = sum(c for _, c in langs) or 1
    raw = [c * 100 / tot for _, c in langs]
    base = [int(x) for x in raw]
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - base[i], reverse=True)[:100 - sum(base)]:
        base[i] += 1
    return base


def stats_svg(st, langs):
    w, h = 840, 250
    rnd = random.Random(5)
    b = [card(0, 0, 412, h)] + title(18, 32, "Stats", "last 12 months")
    items = [("Commits", st["commits"]), ("PRs", st["prs"]), ("Issues", st["issues"]),
             ("Stars", st["stars"]), ("Repos", st["repos"])]
    mx, base = max(v for _, v in items) or 1, 186
    for i, (name, v) in enumerate(items):
        x0 = 36 + i * 74
        rows = 0 if v == 0 else max(1, round(10 * math.log1p(v) / math.log1p(mx)))
        t0 = 1.0 + i * 0.22
        for r in range(rows):
            lvl = LV[1 + int(3 * r / max(rows - 1, 1))]
            for c in range(3):
                b.append(R(x0 + c * 11, base - (r + 1) * 11, 9, lvl, 2, pop=t0 + r * 0.08 + c * 0.02,
                           sw=(r * 0.13 + c * 0.05 + i * 0.3) % 3.2))
        b.append(T(x0 + 15.5, base - rows * 11 - 8, str(v), "b", 13, "middle", fade=t0 + rows * 0.08 + 0.1))
        b.append(T(x0 + 15.5, 208, name, "m", 11, "middle", fade=t0))
    b.append(G(f'<line x1="30" y1="{base + 4}" x2="384" y2="{base + 4}" stroke="{LV[1]}" '
               f'stroke-width="2" stroke-dasharray="2 4"/>', 0.8))
    b.append(T(206, 226, "log scale", "m", 9, "middle", fade=2.0))

    b += [card(428, 0, 412, h)] + title(446, 32, "Languages", "by repository", 0.15)
    counts = waffle_counts(langs)
    cells = []
    for li, n in enumerate(counts):
        cells += [LANG_COLORS[min(li, 4)]] * n
    for i, col in enumerate(cells):
        r, c = divmod(i, 10)
        b.append(R(452 + c * 13, 58 + r * 13, 11, col, 2, pop=1.0 + i * 0.014 + rnd.random() * 0.1,
                   sw=((r + c) * 0.12) % 3.2))
    for li, ((name, _), n) in enumerate(zip(langs, counts)):
        y = 84 + li * 26
        d = 1.8 + li * 0.2
        b += [R(646, y - 9, 10, LANG_COLORS[min(li, 4)], 2, pop=d), T(664, y, name, "", 12, fade=d),
              T(816, y, f"{n}%", "b", 12, "end", fade=d)]
    b.append(T(452, 222, "1 square = 1%", "m", 9, fade=2.4))
    return svg(w, h, b, outer=False)


def contributions_svg(days, best, cur, total):
    w = 840
    b = title(24, 32, "Contributions", "last 12 months")
    first = min(days)
    sunday = first - timedelta(days=(first.weekday() + 1) % 7)
    gx, gy, pitch = 64, 62, 11
    last_label, last_month = -10, None
    for d in sorted(days):
        wk, row = (d - sunday).days // 7, (d.weekday() + 1) % 7
        lv, n = days[d]
        x, y = gx + wk * pitch, gy + row * pitch
        streak = best[1] and best[1] <= d <= best[2]
        extra = f' stroke="{STREAK}" stroke-width="1.2"' if streak else ""
        hot = lv > 0
        b.append(R(x, y, 9, LV[lv], 2, extra, pop=0.4 + wk * 0.032 + row * 0.012,
                   tw=(((wk * 0.1) + row * 0.15) % 3) if hot else None))
        if row == 0:
            m = d.month
            if m != last_month and wk - last_label >= 3:
                b.append(T(x, 54, f"{d:%b}", "m", 9, fade=0.5 + wk * 0.032))
                last_label = wk
            last_month = m
    for r, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        b.append(T(gx - 8, gy + r * pitch + 8, name, "m", 9, "end", fade=0.5))
    b.append(R(gx, 150, 9, LV[3], 2, f' stroke="{STREAK}" stroke-width="1.2"', pop=2.2))
    b.append(T(gx + 15, 158, "longest streak", "m", 9, fade=2.2))
    b.append(T(gx + 520, 158, "Less", "m", 9, "end", fade=2.2))
    b += [R(gx + 526 + i * 11, 150, 9, LV[i], 2, pop=2.2 + i * 0.05) for i in range(5)]
    b.append(T(gx + 584, 158, "More", "m", 9, fade=2.2))
    b.append(T(gx, 184, f"{total} contributions in the last year", "", 11, fade=2.4))
    b.append(G(f'<line x1="706" y1="48" x2="706" y2="176" stroke="{LV[1]}" stroke-width="3" '
               f'stroke-dasharray="2 5"/>', 1.0))
    x = 722
    b += [T(x, 54, "Total contributions", "m", 10, fade=1.6), T(x, 76, str(total), "b", 20, fade=1.8),
          T(x, 90, f"{min(days):%b} {min(days).day}, {min(days).year} - Present", "m", 9, fade=1.9),
          T(x, 112, "Current streak", "m", 10, fade=2.1), T(x, 134, f"{cur[0]} days", "b", 20, fade=2.3),
          T(x, 148, rng(cur[1], cur[2]), "m", 9, fade=2.4),
          T(x, 168, "Longest streak", "m", 10, fade=2.6), T(x, 190, f"{best[0]} days", "b g", 20, fade=2.8),
          T(x, 203, rng(best[1], best[2]), "m", 9, fade=2.9)]
    return svg(w, 216, b)


def section_svg(name, sub):
    w, h, n = 840, 56, 28
    b = title(24, 33, name, sub)
    for i in range(n):
        b.append(R(516 + i * 11, 24, 8, ramp(i / (n - 1)), 1.5, pop=0.4 + i * 0.05, sw=i * 0.07))
    return svg(w, h, b)


def repo_svg(r, idx=0):
    w, h = 408, 118
    d0 = idx * 0.3
    b = [G(f'<path d="M3 1h9v14H5a2 2 0 0 1-2-2z" fill="none" stroke="{GREEN}" stroke-width="1.4" '
           f'transform="translate(16,16) scale(1.15)"/>', d0),
         T(42, 30, clip(r["name"], 26), "b", 15, typ=(d0 + 0.2, min(len(r["name"]), 26))),
         T(42, 45, f'github.com/{USER.lower()}/{clip(r["name"], 40)}', "m", 9, fade=d0 + 0.5)]
    for i in range(9):
        cx, cy = divmod(i, 3)
        b.append(R(w - 40 + cx * 8, 16 + cy * 8, 6, LV[1 + (i * 2) % 4], 1, pop=d0 + 0.2 + i * 0.05, tw=i * 0.3))
    lines = textwrap.wrap(r["desc"] or "No description yet.", 52)
    if len(lines) > 2:
        lines = [lines[0], clip(lines[1], 49)]
    for i, line in enumerate(lines):
        b.append(T(18, 72 + i * 15, line, "", 11, typ=(d0 + 0.7 + i * 0.5, len(line))))
    if r["lang"]:
        b.append(G(f'<circle cx="22" cy="104" r="4" fill="{DOT_COLORS.get(r["lang"], MUTED)}"/>', d0 + 1.8))
        b.append(T(32, 108, r["lang"], "m", 10, fade=d0 + 1.8))
    b.append(T(w - 18, 108, f'★ {r["stars"]}', "m", 11, "end", fade=d0 + 1.8))
    return svg(w, h, b)


def link_svg(name):
    w, h = 300, 84
    b = [R(26 + (i % 2) * 18, 24 + (i // 2) * 18, 16, LV[2 + i % 3], 2, pop=i * 0.1, tw=i * 0.4) for i in range(4)]
    b.append(T(76, 52, name, "b", 22, typ=(0.3, len(name))))
    arrow = ["..XXX", "...XX", "..X.X", ".X...", "X...."]
    for r, row in enumerate(arrow):
        for c, v in enumerate(row):
            if v == "X":
                b.append(R(232 + c * 8, 26 + r * 8, 6, LV[2 + (r + c) % 3], 1, pop=0.5 + (r + c) * 0.05,
                           sw=(r + c) * 0.2))
    return svg(w, h, b)


def footer_svg():
    w, h, n = 840, 104, 48
    b = [T(24, 36, "$", "g b", 14, fade=0.1), T(42, 36, "git push origin main", "", 14, typ=(0.3, 20))]
    for i in range(n):
        b.append(R(24 + i * 16.5, 50, 12, ramp(i / (n - 1)), 2, pop=1.0 + i * 0.045, sw=i * 0.06))
    end = 1.0 + n * 0.045 + 0.1
    b += [T(24, 90, "Everything up-to-date", "g b", 14, typ=(end, 21)),
          T(816, 90, f"github.com/{USER.lower()}", "m", 11, "end", fade=end + 0.4)]
    return svg(w, h, b)


# ----------------------------------------------------------------- readme ---
def readme(repos):
    def img(src, alt, width="100%"):
        return f'<img src="assets/{src}" width="{width}" alt="{escape(alt)}">'

    cards = "\n".join(f'  <a href="{r["url"]}">{img(f"repo-{i + 1}.svg", r["name"], "49%")}</a>'
                      for i, r in enumerate(repos))
    buttons = "\n\n".join(
        f'<p align="center">\n  <a href="{url}">{img(f"link-{n.lower()}.svg", n, "300")}</a>\n</p>'
        for n, url in LINKS)
    return f"""<p align="center">{img("header.svg", f"{USER} profile header")}</p>
<p align="center">{img("about.svg", "About")}</p>
<p align="center">{img("stats.svg", "Stats and languages")}</p>
<p align="center">{img("contributions.svg", "Contributions")}</p>
<p align="center">{img("projects.svg", "Projects")}</p>

<p align="center">
{cards}
</p>
{chr(10) + buttons + chr(10) if buttons else ""}
<p align="center">{img("footer.svg", "git push origin main")}</p>
"""


# ------------------------------------------------------------------- main ---
def main():
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.svg"):   # drop cards from earlier versions (e.g. removed link buttons)
        old.unlink()

    repos_live = get_repos()
    all_repos = usable(repos_live or FALLBACK_REPOS)
    top = pick_repos(all_repos)
    cal_live = get_calendar()
    days = cal_live or synthetic_calendar()
    stats = get_stats(all_repos)
    best, cur = streaks(days)
    total = sum(n for _, n in days.values()) if cal_live else 473

    counts = {}
    for r in all_repos:
        if r["lang"]:
            counts[r["lang"]] = counts.get(r["lang"], 0) + 1
    langs = sorted(counts.items(), key=lambda kv: -kv[1]) or [("Python", 1)]
    if len(langs) > 5:
        langs = langs[:4] + [("Other", sum(c for _, c in langs[4:]))]

    files = {}

    def add(fname, off, fn, *args):
        set_off(off)
        files[fname] = fn(*args)

    add("header.svg", "header", header_svg, avatar_grid())
    add("about.svg", "about", about_svg, cur, best[0], total)
    add("stats.svg", "stats", stats_svg, stats, langs)
    add("contributions.svg", "contrib", contributions_svg, days, best, cur, total)
    add("projects.svg", "projects", section_svg, "Projects", "click a card to open it")
    for i, r in enumerate(top):
        add(f"repo-{i + 1}.svg", "repo", repo_svg, r, i)
    for name, _ in LINKS:
        add(f"link-{name.lower()}.svg", "repo", link_svg, name)
    add("footer.svg", "footer", footer_svg)

    for fn, content in files.items():
        (OUT / fn).write_text(content, encoding="utf-8")
    Path("README.md").write_text(readme(top), encoding="utf-8")
    shown = ", ".join(r["name"] for r in top)
    print(f"repos: {'live' if repos_live else 'fallback'} | calendar: {'live' if cal_live else 'fallback'} | "
          f"total={total} best={best[0]} current={cur[0]} | projects shown: {shown} | "
          f"wrote {len(files)} svgs + README.md")


if __name__ == "__main__":
    main()
