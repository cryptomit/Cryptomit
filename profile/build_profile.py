#!/usr/bin/env python3
"""Generate the Cryptomit profile SVG set.

Stdlib only. Reads aggregate GitHub counts and writes dark/light art.

Privacy: private repository names, client names, and build details are never
requested into the artwork, never written to disk, and never printed.
Only aggregate counts leave the network calls.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from letterforms import ITALIC, ITALIC_UPEM, ROMAN, ROMAN_UPEM, SEAL  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SEED_PATH = Path(__file__).resolve().parent / "stats.json"
DUBAI = timezone(timedelta(hours=4))

HERO_W, HERO_H = 1200, 560
BOARD_W, BOARD_H = 1200, 640
MUSIC_W, MUSIC_H = 1200, 156

THEMES = {
    "dark": {
        "bg": "#0B0D12",
        "ink": "#F5F0E6",
        "muted": "#A79B88",
        "gold": "#D4AF37",
        "gold_bright": "#F3E2A9",
        "gold_deep": "#8C7332",
        "disc": "#10131A",
        "seal": "#C0392B",
        "seal_ink": "#0B0D12",
        "wordmark": "url(#brush)",
        "deck": "#F5F0E6",
        "edge": "#07090E",
        "frame_o": 0.42,
        "track": "#1B1F2A",
        "cell": ["#171A22", "#4A3B18", "#7D6230", "#C6A34E", "#F0D48A"],
        "today": "#F3E2A9",
        "skyline": "#D4AF37",
        "monogram": "#F5F0E6",
        "star": "#F5F0E6",
        "dust": "#F3E2A9",
    },
    "light": {
        "bg": "#FAF8F4",
        "ink": "#111318",
        "muted": "#6F675C",
        "gold": "#B08D32",
        "gold_bright": "#E4C56A",
        "gold_deep": "#7A6120",
        "disc": "#F4EFE6",
        "seal": "#C0392B",
        "seal_ink": "#FAF8F4",
        "wordmark": "#111318",
        "deck": "#3F382F",
        "edge": "#F1EADF",
        "frame_o": 0.55,
        "track": "#E8E0D2",
        "cell": ["#EFE8DC", "#E7D5A6", "#D2B15E", "#B08D32", "#7C6118"],
        "today": "#111318",
        "skyline": "#8C6E1E",
        "monogram": "#111318",
        "star": "#B08D32",
        "dust": "#B08D32",
    },
}


def fnum(n: float) -> str:
    text = f"{n:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def load_seed() -> dict:
    if SEED_PATH.is_file():
        data = json.loads(SEED_PATH.read_text())
    else:
        data = {}
    seed = {
        "projects": int(data.get("projects", 4)),
        "commits": str(data.get("commits", "12+")),
        "builds": int(data.get("builds", 20)),
        "upgrades": int(data.get("upgrades", 9)),
        "live_shipped": int(data.get("live_shipped", 2)),
        "weekly_goal": int(data.get("weekly_goal", 7) or 7),
        "baseline": data.get("baseline") if isinstance(data.get("baseline"), dict) else {},
    }
    return seed


def write_seed(seed: dict) -> None:
    payload = {
        "projects": seed["projects"],
        "commits": seed["commits"],
        "builds": seed["builds"],
        "upgrades": seed["upgrades"],
        "live_shipped": seed["live_shipped"],
        "weekly_goal": seed["weekly_goal"],
        "baseline": seed.get("baseline") or {},
    }
    text = json.dumps(payload, indent=2) + "\n"
    tmp = SEED_PATH.with_suffix(".json.tmp")
    tmp.write_text(text)
    tmp.replace(SEED_PATH)


def format_commits(seed: str, delta: int) -> str:
    match = re.fullmatch(r"(\d+)\s*(\+)?", str(seed).strip())
    if not match:
        return str(seed)
    base = int(match.group(1))
    plus = bool(match.group(2))
    if plus and delta <= 0:
        return f"{base}+"
    return f"{base + max(0, delta):,}"


def format_int(value: int) -> str:
    return f"{int(value):,}"


def apply_baseline(seed: dict, live: dict) -> dict:
    """Add growth above the first observed aggregate. Never decreases."""
    baseline = dict(seed.get("baseline") or {})
    deltas = {}
    for key, value in live.items():
        if value is None:
            deltas[key] = 0
            continue
        value = max(0, int(value))
        if key not in baseline:
            baseline[key] = value
            deltas[key] = 0
        else:
            deltas[key] = max(0, value - int(baseline[key]))
    seed["baseline"] = baseline
    return deltas


# --- GitHub aggregate reads. Names never leave these functions. ---

def _request(url: str, token: str | None, method: str = "GET", body: bytes | None = None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "cryptomit-profile",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read()
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def fetch_json(url: str, token: str | None, method: str = "GET", body: bytes | None = None):
    raw = _request(url, token, method, body)
    if raw is None:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        return None


def repo_identity() -> tuple[str, str]:
    env = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in env and not env.startswith("/"):
        owner, name = env.split("/", 1)
        if owner and name:
            return owner, name
    try:
        url = subprocess.check_output(
            ["git", "config", "--get", "remote.origin.url"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        url = ""
    match = re.search(r"github\.com[:/]([^/]+)/([^/.\s]+)", url)
    if match:
        return match.group(1), match.group(2)
    return "cryptomit", "Cryptomit"


def public_repo_count(owner: str, token: str | None):
    data = fetch_json(f"https://api.github.com/users/{urllib.parse.quote(owner)}", token)
    if not isinstance(data, dict) or "public_repos" not in data:
        return None
    return int(data["public_repos"])


def authored_commit_count(owner: str, token: str | None):
    query = urllib.parse.quote(f"author:{owner} is:public")
    data = fetch_json(
        f"https://api.github.com/search/commits?q={query}&per_page=1",
        token,
    )
    if not isinstance(data, dict) or "total_count" not in data:
        return None
    count = int(data["total_count"])
    return count


def release_count(owner: str, token: str | None):
    listing = fetch_json(
        f"https://api.github.com/users/{urllib.parse.quote(owner)}/repos?per_page=100&type=owner",
        token,
    )
    if not isinstance(listing, list):
        return None
    names = []
    for repo in listing:
        if isinstance(repo, dict) and not repo.get("fork") and isinstance(repo.get("name"), str):
            names.append(repo["name"])
    total = 0
    for name in names:
        page_total = 0
        for page in range(1, 4):
            rel = fetch_json(
                "https://api.github.com/repos/"
                f"{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}/releases?per_page=100&page={page}",
                token,
            )
            if not isinstance(rel, list):
                return None
            page_total += len(rel)
            if len(rel) < 100:
                break
        total += page_total
    return total


def workflow_run_count(full_repo: str, event: str, token: str | None):
    data = fetch_json(
        f"https://api.github.com/repos/{full_repo}/actions/runs?per_page=1&event={urllib.parse.quote(event)}",
        token,
    )
    if not isinstance(data, dict) or "total_count" not in data:
        return None
    return int(data["total_count"])


def calendar_graphql(owner: str, token: str, start, end):
    query = """
    query($login:String!,$from:DateTime!,$to:DateTime!) {
      user(login:$login) {
        contributionsCollection(from:$from, to:$to) {
          contributionCalendar {
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    body = json.dumps(
        {
            "query": query,
            "variables": {
                "login": owner,
                "from": f"{start.isoformat()}T00:00:00Z",
                "to": f"{end.isoformat()}T23:59:59Z",
            },
        }
    ).encode("utf-8")
    data = fetch_json("https://api.github.com/graphql", token, "POST", body)
    if not isinstance(data, dict):
        return None
    user = (data.get("data") or {}).get("user")
    if not isinstance(user, dict):
        return None
    weeks = (
        user.get("contributionsCollection", {})
        .get("contributionCalendar", {})
        .get("weeks", [])
    )
    counts = {}
    for week in weeks:
        if not isinstance(week, dict):
            continue
        for day in week.get("contributionDays") or []:
            if not isinstance(day, dict):
                continue
            date = day.get("date")
            if isinstance(date, str):
                counts[date] = int(day.get("contributionCount") or 0)
    return counts or None


def calendar_html(owner: str):
    raw = _request(
        f"https://github.com/users/{urllib.parse.quote(owner)}/contributions",
        token=None,
    )
    if raw is None:
        return None
    html = raw.decode("utf-8", "replace")
    pattern = re.compile(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="\d"[^>]*>\s*</td>\s*'
        r"<tool-tip[^>]*>(.*?)</tool-tip>",
        re.I,
    )
    counts = {}
    for date, tip in pattern.findall(html):
        match = re.search(r"(\d+)\s+contribution", tip, re.I)
        counts[date] = int(match.group(1)) if match else 0
    if len(counts) < 20:
        return None
    return counts


def calendar_git():
    try:
        log = subprocess.check_output(
            ["git", "log", "--pretty=format:%cI%x09%an%x09%s"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {}
    counts: dict[str, int] = {}
    for line in log.splitlines():
        parts = line.split("\t", 2)
        if len(parts) < 3:
            continue
        stamp, author, subject = parts
        if "github-actions" in author.lower() or "[skip ci]" in subject.lower():
            continue
        try:
            day = datetime.fromisoformat(stamp).astimezone(DUBAI).date().isoformat()
        except ValueError:
            continue
        counts[day] = counts.get(day, 0) + 1
    return counts


def activity_series(owner: str, token: str | None, today):
    start = today - timedelta(days=27)
    counts = None
    if token:
        counts = calendar_graphql(owner, token, start, today)
    if counts is None:
        counts = calendar_html(owner)
    if counts is None:
        counts = calendar_git()
    series = []
    for offset in range(27, -1, -1):
        day = (today - timedelta(days=offset)).isoformat()
        series.append(int(counts.get(day, 0)) if counts else 0)
    return series


def gather(seed: dict, now: datetime) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    token = token.strip() or None
    owner, name = repo_identity()
    full = f"{owner}/{name}"
    offline = os.environ.get("PROFILE_OFFLINE") == "1"
    live = {
        "projects": None,
        "commits": None,
        "builds": None,
        "releases": None,
        "dispatches": None,
    }
    if not offline:
        live["projects"] = public_repo_count(owner, token)
        live["commits"] = authored_commit_count(owner, token)
        live["releases"] = release_count(owner, token)
        if token:
            parts = [
                workflow_run_count(full, event, token)
                for event in ("push", "release")
            ]
            live["builds"] = None if any(part is None for part in parts) else sum(parts)
            live["dispatches"] = workflow_run_count(full, "repository_dispatch", token)
    deltas = apply_baseline(seed, live)
    today = now.date()
    series = activity_series(owner, None if offline else token, today)
    week = sum(series[-7:])
    goal = max(1, int(seed["weekly_goal"]))
    percent = max(0, min(100, round(100 * week / goal)))
    return {
        "projects": format_int(seed["projects"] + deltas["projects"]),
        "commits": format_commits(seed["commits"], deltas["commits"]),
        "builds": format_int(seed["builds"] + deltas["builds"]),
        "upgrades": format_int(seed["upgrades"] + deltas["releases"]),
        "shipped": format_int(seed["live_shipped"] + deltas["dispatches"]),
        "series": series,
        "week": week,
        "goal": goal,
        "percent": percent,
        "synced": now.strftime("%d %b %Y · %H:%M").upper(),
    }


# --- Lettering ---

def draw_text(glyphs, upem, text, x, y, em, fill, tracking_em=0.0, anchor="start"):
    scale = em / upem
    tracking = tracking_em * upem
    advances = []
    for ch in text:
        if ch == " " and ch not in glyphs:
            advances.append(upem * 0.34)
            continue
        if ch not in glyphs:
            raise KeyError(ch)
        advances.append(glyphs[ch][0])
    total = sum(advances) + tracking * max(0, len(text) - 1)
    width = total * scale
    if anchor == "middle":
        x -= width / 2
    elif anchor == "end":
        x -= width
    parts = []
    cursor = 0.0
    for index, ch in enumerate(text):
        if ch == " " and ch not in glyphs:
            adv, path = upem * 0.34, ""
        else:
            adv, path = glyphs[ch]
        if path:
            tx = x + cursor * scale
            parts.append(
                f'<g transform="translate({fnum(tx)},{fnum(y)}) scale({scale:.5f},{-scale:.5f})">'
                f'<path d="{path}" fill="{fill}"/></g>'
            )
        cursor += adv
        if index < len(text) - 1:
            cursor += tracking
    return "".join(parts), width


def level_for(count: int) -> int:
    if count <= 0:
        return 0
    if count == 1:
        return 1
    if count <= 3:
        return 2
    if count <= 6:
        return 3
    return 4


def seal_paths(fill: str) -> str:
    """来 over 财, knocked out of the vermilion plaque."""
    blocks = []
    boxes = [("来", 26, 18, 60), ("财", 26, 80, 58)]
    for ch, x, y, size in boxes:
        path, bounds = SEAL[ch]
        x0, y0, x1, y1 = bounds
        gw, gh = x1 - x0, y1 - y0
        scale = size / max(gw, gh)
        pad_x = (size - gw * scale) / 2
        pad_y = (size - gh * scale) / 2
        tx = x + pad_x - x0 * scale
        ty = y + pad_y + y1 * scale
        blocks.append(
            f'<g transform="translate({fnum(tx)},{fnum(ty)}) scale({scale:.5f},{-scale:.5f})">'
            f'<path d="{path}" fill="{fill}"/></g>'
        )
    return "".join(blocks)


def portrait_data() -> str | None:
    for name in ("portrait.jpg", "portrait.jpeg", "portrait.png", "portrait.webp"):
        path = ASSETS / name
        if path.is_file() and path.stat().st_size > 0:
            mime = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
            }[path.suffix.lower()]
            import base64

            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            return f"data:{mime};base64,{encoded}"
    return None


def poly(points, fill: str) -> str:
    pts = " ".join(f"{fnum(x)},{fnum(y)}" for x, y in points)
    return f'<polygon points="{pts}" fill="{fill}"/>'


def rect(x, y, w, h, fill: str) -> str:
    return (
        f'<rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(w)}" height="{fnum(h)}" fill="{fill}"/>'
    )


def skyline(cx: float, cy: float, radius: float, fill: str) -> str:
    """Dubai frieze under the monogram: sail, tower cluster, Khalifa needle."""
    base = cy + radius + 16
    # Roofs stay below the CM baseline (cy - 46) so the letters stay clear.
    parts = []

    def block(x, top, w):
        parts.append(rect(x, top, w, base - top, fill))

    def peak(x, top, w, rise):
        block(x, top, w)
        parts.append(poly([(x - 0.5, top + 0.5), (x + w / 2, top - rise), (x + w + 0.5, top + 0.5)], fill))

    block(cx - 84, cy + 22, 18)
    block(cx - 64, cy + 4, 12)
    parts.append(rect(cx - 59, cy - 10, 1.5, 14, fill))
    block(cx - 50, cy + 14, 12)
    # Burj Al Arab.
    sail = (
        f"M {fnum(cx - 36)} {fnum(base)} "
        f"C {fnum(cx - 32)} {fnum(cy + 6)} {fnum(cx - 18)} {fnum(cy - 22)} {fnum(cx - 4)} {fnum(cy - 2)} "
        f"C {fnum(cx + 8)} {fnum(cy + 16)} {fnum(cx + 4)} {fnum(cy + 46)} {fnum(cx)} {fnum(base)} Z"
    )
    parts.append(f'<path d="{sail}" fill="{fill}"/>')
    block(cx + 6, cy + 10, 9)
    peak(cx + 18, cy + 2, 12, 16)
    peak(cx + 33, cy + 8, 10, 14)
    # Burj Khalifa, right of centre, tallest roof still clear of the monogram.
    tip_x = cx + 52
    tip_y = cy - 8
    steps = [(2.2, 0), (5.5, 16), (9, 32), (13, 48), (18, 66), (24, 84)]
    right = [(tip_x + w / 2, tip_y + dy) for w, dy in steps]
    left = [(tip_x - w / 2, tip_y + dy) for w, dy in reversed(steps)]
    parts.append(
        poly(
            [(tip_x, tip_y)]
            + right
            + [(tip_x + steps[-1][0] / 2, base), (tip_x - steps[-1][0] / 2, base)]
            + left,
            fill,
        )
    )
    block(cx + 70, cy + 12, 11)
    return "".join(parts)


def style_block(extra: str) -> str:
    return f"""<style>
      text {{
        font-family: "Gill Sans", "Avenir Next", "Trebuchet MS", "Segoe UI", Helvetica, Arial, sans-serif;
      }}
      @media (prefers-reduced-motion: reduce) {{
        .motion {{ animation: none !important; }}
      }}
      {extra}
    </style>"""


def hero_css(cx: float, cy: float) -> str:
    motes = []
    rings = []
    # Outward stardust. Circles are placed at their resting point; motion
    # travels from the singularity so a reduced-motion freeze still reads.
    for i in range(18):
        angle = math.radians(-180 + i * (360 / 18) + (i % 3) * 6)
        dist = 54 + (i * 23) % 168
        dx = math.cos(angle) * dist
        dy = math.sin(angle) * dist * 0.72
        dur = 9 + (i % 5) * 1.4
        delay = (i * 1.7) % dur
        motes.append(
            f"""@keyframes mote{i} {{
        0% {{ transform: translate({fnum(-dx)}px, {fnum(-dy)}px); opacity: 0; }}
        18% {{ opacity: .9; }}
        100% {{ transform: translate(0px, 0px); opacity: 0; }}
      }}
      .mote{i} {{
        animation: mote{i} {fnum(dur)}s linear infinite;
        animation-delay: -{fnum(delay)}s;
      }}"""
        )
    for i, dur in enumerate((26, 18, 34)):
        rings.append(
            f"""@keyframes flow{i} {{ to {{ stroke-dashoffset: -640; }} }}
      .flow{i} {{ animation: flow{i} {dur}s linear infinite; }}"""
        )
    return f"""
      @keyframes bang {{
        0% {{ transform: scale(0.05); opacity: 0; }}
        14% {{ opacity: .65; }}
        100% {{ transform: scale(1); opacity: 0; }}
      }}
      .shock {{
        transform-box: fill-box;
        transform-origin: center;
        vector-effect: non-scaling-stroke;
        animation: bang 8.4s ease-out infinite;
      }}
      @keyframes core {{
        0%, 100% {{ transform: scale(0.82); opacity: .75; }}
        50% {{ transform: scale(1.18); opacity: 1; }}
      }}
      .core {{
        transform-box: fill-box;
        transform-origin: center;
        animation: core 3.6s ease-in-out infinite;
      }}
      @keyframes twinkle {{
        0%, 100% {{ opacity: .15; }}
        50% {{ opacity: .95; }}
      }}
      .tw {{ animation: twinkle 4.8s ease-in-out infinite; }}
      {"".join(rings)}
      {"".join(motes)}
    """


def hero_svg(theme_name: str, theme: dict) -> str:
    t = theme
    cx, cy = 820, 392
    coin_x, coin_y, coin_r = 164, 286, 112
    word_x, word_y = 312, 268
    word, word_w = draw_text(
        ROMAN, ROMAN_UPEM, "CRYPTOMIT", word_x, word_y, 78, t["wordmark"], 0.145
    )
    deck, _deck_w = draw_text(
        ITALIC, ITALIC_UPEM, "Born to win, built to collect.", word_x, 328, 30, t["deck"], 0.028
    )
    mono, _mw = draw_text(
        ROMAN, ROMAN_UPEM, "CM", coin_x, coin_y - 46, 56, t["monogram"], -0.02, "middle"
    )
    rng = random.Random(0xC0FFEE)
    stars = []
    for i in range(56):
        sx = rng.uniform(24, HERO_W - 24)
        sy = rng.uniform(20, HERO_H - 20)
        sr = rng.choice((0.6, 0.8, 0.8, 1.1, 1.4))
        opacity = 0.12 + rng.random() * 0.38
        delay = rng.uniform(0, 4.8)
        klass = "tw motion" if i % 3 == 0 else ""
        style = f' style="animation-delay:-{fnum(delay)}s"' if klass else ""
        stars.append(
            f'<circle class="{klass}"{style} cx="{fnum(sx)}" cy="{fnum(sy)}" r="{fnum(sr)}" '
            f'fill="{t["star"]}" opacity="{fnum(opacity)}"/>'
        )
    orbits = []
    for index, (rx, ry, dash, opacity, width) in enumerate(
        ((268, 86, "1.5 9", 0.28, 0.8), (188, 58, "2.2 12", 0.4, 0.9), (112, 34, "1 7", 0.5, 0.7))
    ):
        orbits.append(
            f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" '
            f'stroke="{t["gold"]}" stroke-width="{width}" opacity="{opacity}"/>'
        )
        orbits.append(
            f'<ellipse class="flow{index} motion" cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" '
            f'stroke="{t["gold_bright"]}" stroke-width="{width + 0.35}" stroke-dasharray="{dash}" '
            f'stroke-linecap="round" opacity="0.85"/>'
        )
        orbits.append(
            f'<ellipse class="flow{index} motion" cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" '
            f'stroke="{t["gold_bright"]}" stroke-width="1.4" stroke-dasharray="22 520" '
            f'stroke-linecap="round" opacity="0.9" style="animation-duration:{18 + index * 6}s"/>'
        )
    shocks = []
    for index, (radius, delay) in enumerate(((250, 0), (190, -2.8), (130, -5.6))):
        shocks.append(
            f'<circle class="shock motion" cx="{cx}" cy="{cy}" r="{radius}" fill="none" '
            f'stroke="{t["gold"]}" stroke-width="1.1" style="animation-delay:{delay}s"/>'
        )
    dust = []
    for i in range(18):
        angle = math.radians(-180 + i * (360 / 18) + (i % 3) * 6)
        dist = 54 + (i * 23) % 168
        dx = math.cos(angle) * dist
        dy = math.sin(angle) * dist * 0.72
        dust.append(
            f'<circle class="mote{i} motion" cx="{fnum(cx + dx)}" cy="{fnum(cy + dy)}" r="{1.15 if i % 4 else 1.6}" '
            f'fill="{t["dust"]}"/>'
        )
    ticks = []
    for i in range(12):
        ang = math.radians(i * 30 - 90)
        inner = coin_r + 4
        outer = coin_r + (11 if i % 3 == 0 else 7)
        ticks.append(
            f'<line x1="{fnum(coin_x + math.cos(ang) * inner)}" y1="{fnum(coin_y + math.sin(ang) * inner)}" '
            f'x2="{fnum(coin_x + math.cos(ang) * outer)}" y2="{fnum(coin_y + math.sin(ang) * outer)}" '
            f'stroke="{t["gold"]}" stroke-width="{1.15 if i % 3 == 0 else 0.6}"/>'
        )
    photo = portrait_data()
    portrait = ""
    if photo:
        portrait = (
            f'<image href="{photo}" x="{fnum(coin_x - (coin_r - 7))}" y="{fnum(coin_y - (coin_r - 7))}" '
            f'width="{fnum((coin_r - 7) * 2)}" height="{fnum((coin_r - 7) * 2)}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#coin)"/>'
        )
    rule_w = min(220, word_w * 0.34)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{HERO_W}" height="{HERO_H}" viewBox="0 0 {HERO_W} {HERO_H}" role="img">
  <title>CRYPTOMIT — Born to win, built to collect.</title>
  <desc>CRYPTOMIT. Born to win, built to collect. Vermilion chop seal embossed 来财. Dubai.</desc>
  {style_block(hero_css(cx, cy))}
  <defs>
    <linearGradient id="brush" gradientUnits="userSpaceOnUse" x1="300" y1="0" x2="980" y2="0">
      <stop offset="0%" stop-color="{t["gold_deep"]}"/>
      <stop offset="20%" stop-color="{t["gold_bright"]}"/>
      <stop offset="42%" stop-color="{t["gold"]}"/>
      <stop offset="58%" stop-color="{t["gold_bright"]}"/>
      <stop offset="78%" stop-color="{t["gold"]}"/>
      <stop offset="100%" stop-color="{t["gold_deep"]}"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{t["gold_bright"]}" stop-opacity="0.9"/>
      <stop offset="35%" stop-color="{t["gold"]}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{t["gold"]}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="field" cx="50%" cy="46%" r="78%">
      <stop offset="0%" stop-color="{t["bg"]}"/>
      <stop offset="62%" stop-color="{t["bg"]}"/>
      <stop offset="100%" stop-color="{t["edge"]}"/>
    </radialGradient>
    <clipPath id="coin">
      <circle cx="{coin_x}" cy="{coin_y}" r="{coin_r - 7}"/>
    </clipPath>
  </defs>
  <rect width="{HERO_W}" height="{HERO_H}" fill="url(#field)"/>
  {"".join(stars)}
  {"".join(orbits)}
  {"".join(shocks)}
  <circle cx="{cx}" cy="{cy}" r="46" fill="url(#glow)"/>
  <circle class="core motion" cx="{cx}" cy="{cy}" r="4.2" fill="{t["gold_bright"]}"/>
  {"".join(dust)}
  {"".join(ticks)}
  <circle cx="{coin_x}" cy="{coin_y}" r="{coin_r}" fill="none" stroke="{t["gold"]}" stroke-width="1.25"/>
  <circle cx="{coin_x}" cy="{coin_y}" r="{coin_r - 5}" fill="none" stroke="{t["gold"]}" stroke-width="0.45" opacity="0.75"/>
  <g clip-path="url(#coin)">
    <circle cx="{coin_x}" cy="{coin_y}" r="{coin_r - 7}" fill="{t["disc"]}"/>
    {skyline(coin_x, coin_y, coin_r - 7, t["skyline"])}
    {mono}
  </g>
  {portrait}
  <text x="{word_x}" y="186" fill="{t["gold"]}" font-size="11" letter-spacing="0.42em">DUBAI</text>
  {word}
  <line x1="{word_x}" y1="292" x2="{fnum(word_x + rule_w)}" y2="292" stroke="{t["gold"]}" stroke-width="1"/>
  {deck}
  <g transform="translate(1004,64) rotate(-11 56 75)">
    <rect x="3" y="4" width="112" height="150" fill="{t["seal"]}" opacity="0.28"/>
    <rect width="112" height="150" fill="{t["seal"]}"/>
    <rect x="7" y="7" width="98" height="136" fill="none" stroke="{t["seal_ink"]}" stroke-width="1.4"/>
    <rect x="11" y="11" width="90" height="128" fill="none" stroke="{t["seal_ink"]}" stroke-width="0.6" opacity="0.8"/>
    {seal_paths(t["seal_ink"])}
  </g>
</svg>
"""


def board_css() -> str:
    return """
      @keyframes shimmer {
        0% { transform: translateX(-90px); opacity: 0; }
        18% { opacity: .7; }
        82% { opacity: .55; }
        100% { transform: translateX(760px); opacity: 0; }
      }
      .shimmer { animation: shimmer 2.8s ease-in-out infinite; }
    """


def board_svg(theme: dict, stats: dict) -> str:
    t = theme
    pad = 52
    inner = BOARD_W - pad * 2
    percent = int(stats["percent"])
    track_x, track_y, track_h = pad, 168, 16
    track_w = inner
    fill_w = 0 if percent <= 0 else max(track_h, track_w * percent / 100)
    gap_x = 12
    cell_w = (inner - gap_x * 6) / 7
    cell_h = 32
    gap_y = 9
    grid_y = 292
    series = stats["series"]
    labels = stats["weekday_labels"]
    cells = []
    for index, count in enumerate(series):
        col = index % 7
        row = index // 7
        x = pad + col * (cell_w + gap_x)
        y = grid_y + row * (cell_h + gap_y)
        lvl = level_for(count)
        stroke = ""
        if index == len(series) - 1:
            stroke = f' stroke="{t["today"]}" stroke-width="1.4"'
        cells.append(
            f'<rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(cell_w)}" height="{cell_h}" rx="2" '
            f'fill="{t["cell"][lvl]}"{stroke}/>'
        )
    headers = []
    for col, label in enumerate(labels):
        x = pad + col * (cell_w + gap_x) + cell_w / 2
        headers.append(
            f'<text x="{fnum(x)}" y="{grid_y - 12}" text-anchor="middle" fill="{t["muted"]}" '
            f'font-size="10" letter-spacing="0.18em">{label}</text>'
        )
    legend = []
    legend_x = BOARD_W - pad - 78 - (5 * 14 + 4 * 6)
    for i in range(5):
        legend.append(
            f'<rect x="{legend_x + i * 20}" y="232" width="14" height="10" rx="1" fill="{t["cell"][i]}"/>'
        )
    metrics = [
        (stats["projects"], "PROJECTS"),
        (stats["commits"], "COMMITS"),
        (stats["builds"], "BUILDS"),
        (stats["upgrades"], "UPGRADES"),
        (stats["shipped"], "SHIPPED"),
    ]
    figures = []
    col_w = inner / 5
    for index, (value, label) in enumerate(metrics):
        center = pad + col_w * index + col_w / 2
        figures.append(
            draw_text(ROMAN, ROMAN_UPEM, value, center, 548, 48, t["wordmark"], 0.02, "middle")[0]
        )
        figures.append(
            f'<text x="{fnum(center)}" y="578" text-anchor="middle" fill="{t["muted"]}" '
            f'font-size="11" letter-spacing="0.28em">{label}</text>'
        )
        if index:
            x = pad + col_w * index
            figures.append(
                f'<line x1="{fnum(x)}" y1="512" x2="{fnum(x)}" y2="586" stroke="{t["gold"]}" '
                f'stroke-opacity="0.28" stroke-width="1"/>'
            )
    pill = f"LAST SYNCED · {stats['synced']} · UTC+4 (DUBAI)"
    pill_w = 468
    pill_x = BOARD_W - pad - pill_w
    sub = f"{stats['week']} THIS WEEK   ·   GOAL {stats['goal']}"
    percent_art = draw_text(
        ROMAN, ROMAN_UPEM, f"{percent}%", BOARD_W - pad, 132, 36, t["wordmark"], 0.02, "end"
    )[0]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BOARD_W}" height="{BOARD_H}" viewBox="0 0 {BOARD_W} {BOARD_H}" role="img">
  <title>Live shipping progress</title>
  <desc>Aggregate telemetry only. Projects {stats["projects"]}. Commits {stats["commits"]}. Builds {stats["builds"]}. Version upgrades {stats["upgrades"]}. Live shipped {stats["shipped"]}. {pill}.</desc>
  {style_block(board_css())}
  <defs>
    <linearGradient id="brush" gradientUnits="userSpaceOnUse" x1="52" y1="0" x2="1148" y2="0">
      <stop offset="0%" stop-color="{t["gold_deep"]}"/>
      <stop offset="28%" stop-color="{t["gold_bright"]}"/>
      <stop offset="50%" stop-color="{t["gold"]}"/>
      <stop offset="74%" stop-color="{t["gold_bright"]}"/>
      <stop offset="100%" stop-color="{t["gold_deep"]}"/>
    </linearGradient>
    <linearGradient id="shine" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0"/>
      <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="fillclip">
      <rect x="{track_x}" y="{track_y}" width="{fnum(fill_w)}" height="{track_h}" rx="{track_h / 2}"/>
    </clipPath>
  </defs>
  <rect width="{BOARD_W}" height="{BOARD_H}" fill="{t["bg"]}"/>
  <rect x="28" y="28" width="{BOARD_W - 56}" height="{BOARD_H - 56}" fill="none" stroke="{t["gold"]}" stroke-opacity="{t["frame_o"]}" stroke-width="1"/>
  <text x="{pad}" y="78" fill="{t["gold"]}" font-size="12" letter-spacing="0.42em">LIVE BOARD</text>
  <text x="{pad}" y="112" fill="{t["ink"]}" font-size="28" letter-spacing="0.08em">Shipping progress</text>
  <rect x="{pill_x}" y="58" width="{pill_w}" height="28" rx="14" fill="none" stroke="{t["gold"]}" stroke-opacity="0.65"/>
  <text x="{pill_x + pill_w / 2}" y="76" text-anchor="middle" fill="{t["gold"]}" font-size="10" letter-spacing="0.08em">{pill}</text>
  <text x="{pad}" y="156" fill="{t["muted"]}" font-size="11" letter-spacing="0.32em">WEEKLY VELOCITY</text>
  {percent_art}
  <rect x="{track_x}" y="{track_y}" width="{track_w}" height="{track_h}" rx="{track_h / 2}" fill="{t["track"]}"/>
  <g clip-path="url(#fillclip)">
    <rect x="{track_x}" y="{track_y}" width="{track_w}" height="{track_h}" fill="url(#brush)"/>
    <rect class="shimmer motion" x="{track_x}" y="{track_y}" width="90" height="{track_h}" fill="url(#shine)"/>
  </g>
  <text x="{pad}" y="206" fill="{t["muted"]}" font-size="11" letter-spacing="0.22em">{sub}</text>
  <text x="{pad}" y="242" fill="{t["gold"]}" font-size="11" letter-spacing="0.32em">28-DAY CONSISTENCY</text>
  <text x="{legend_x - 58}" y="241" fill="{t["muted"]}" font-size="9" letter-spacing="0.16em">QUIET</text>
  {"".join(legend)}
  <text x="{legend_x + 5 * 20 + 4}" y="241" fill="{t["muted"]}" font-size="9" letter-spacing="0.16em">ACTIVE</text>
  {"".join(headers)}
  {"".join(cells)}
  <line x1="{pad}" y1="492" x2="{BOARD_W - pad}" y2="492" stroke="{t["gold"]}" stroke-opacity="0.28"/>
  {"".join(figures)}
</svg>
"""


def music_css() -> str:
    return """
      @keyframes eq {
        0% { transform: scaleY(0.32); }
        18% { transform: scaleY(0.92); }
        36% { transform: scaleY(0.46); }
        54% { transform: scaleY(1); }
        72% { transform: scaleY(0.38); }
        88% { transform: scaleY(0.74); }
        100% { transform: scaleY(0.32); }
      }
      .bar {
        transform-box: fill-box;
        transform-origin: center bottom;
        animation: eq 1.15s ease-in-out infinite;
      }
      @keyframes pulse {
        0%, 100% { opacity: .35; }
        50% { opacity: 1; }
      }
      .pulse { animation: pulse 1.8s ease-in-out infinite; }
    """


def music_svg(theme: dict) -> str:
    t = theme
    title, _w = draw_text(
        ROMAN, ROMAN_UPEM, "LAILA LAILA LAILA", 78, 108, 32, t["wordmark"], 0.16
    )
    heights = [18, 32, 24, 48, 40, 64, 30, 56, 44, 70, 36, 60, 28, 50, 22, 42, 16, 34]
    bars = []
    bar_w, gap = 5, 8
    bottom = 118
    start = MUSIC_W - 56 - (len(heights) * bar_w + (len(heights) - 1) * gap)
    for i, h in enumerate(heights):
        x = start + i * (bar_w + gap)
        y = bottom - h
        dur = 0.95 + (i % 6) * 0.11
        delay = -(i * 0.14)
        bars.append(
            f'<rect class="bar motion" x="{x}" y="{y}" width="{bar_w}" height="{h}" rx="1.2" '
            f'fill="url(#brush)" style="animation-duration:{fnum(dur)}s;animation-delay:{fnum(delay)}s"/>'
        )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{MUSIC_W}" height="{MUSIC_H}" viewBox="0 0 {MUSIC_W} {MUSIC_H}" role="img">
  <title>NOW PLAYING · LAILA LAILA LAILA</title>
  <desc>Now playing. Laila Laila Laila. A golden equalizer, since GitHub does not play audio inside the profile.</desc>
  {style_block(music_css())}
  <defs>
    <linearGradient id="brush" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0%" stop-color="{t["gold_deep"]}"/>
      <stop offset="55%" stop-color="{t["gold"]}"/>
      <stop offset="100%" stop-color="{t["gold_bright"]}"/>
    </linearGradient>
  </defs>
  <rect width="{MUSIC_W}" height="{MUSIC_H}" fill="{t["bg"]}"/>
  <rect x="28" y="22" width="{MUSIC_W - 56}" height="{MUSIC_H - 44}" fill="none" stroke="{t["gold"]}" stroke-opacity="{t["frame_o"]}" stroke-width="1"/>
  <rect class="pulse motion" x="52" y="58" width="3" height="58" fill="{t["gold"]}"/>
  <text x="72" y="68" fill="{t["gold"]}" font-size="11" letter-spacing="0.38em">NOW PLAYING</text>
  {title}
  {"".join(bars)}
</svg>
"""


def weekday_labels(today) -> list[str]:
    names = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    start = today - timedelta(days=27)
    return [names[(start.weekday() + col) % 7] for col in range(7)]


def validate(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if re.search(r"<\s*script\b", text, re.I):
        raise SystemExit(f"{path.name} contains a script tag")
    if re.search(r"\son[a-z]+\s*=", text, re.I):
        raise SystemExit(f"{path.name} contains an event handler")
    if "javascript:" in text.lower():
        raise SystemExit(f"{path.name} contains a javascript URL")
    ET.fromstring(text.encode("utf-8"))


def build() -> dict:
    now = datetime.now(DUBAI).replace(second=0, microsecond=0)
    seed = load_seed()
    before = json.dumps(seed.get("baseline") or {}, sort_keys=True)
    stats = gather(seed, now)
    stats["weekday_labels"] = weekday_labels(now.date())
    after = json.dumps(seed.get("baseline") or {}, sort_keys=True)
    if after != before:
        write_seed(seed)
    ASSETS.mkdir(parents=True, exist_ok=True)
    files = {
        "hero-dark.svg": hero_svg("dark", THEMES["dark"]),
        "hero-light.svg": hero_svg("light", THEMES["light"]),
        "board-dark.svg": board_svg(THEMES["dark"], stats),
        "board-light.svg": board_svg(THEMES["light"], stats),
        "music-dark.svg": music_svg(THEMES["dark"]),
        "music-light.svg": music_svg(THEMES["light"]),
    }
    for name, svg in files.items():
        path = ASSETS / name
        path.write_text(svg)
        validate(path)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    required = [
        'media="(prefers-color-scheme: dark)"',
        "assets/hero-dark.svg",
        "assets/hero-light.svg",
        "assets/board-dark.svg",
        "assets/board-light.svg",
        "assets/music-dark.svg",
        "assets/music-light.svg",
        "Born to win, built to collect.",
        "Laila Laila Laila",
        "youtube.com/watch?v=k70P9keuKAo",
    ]
    for item in required:
        if item not in readme:
            raise SystemExit(f"README.md is missing {item}")
    hero = (ASSETS / "hero-dark.svg").read_text(encoding="utf-8")
    for item in ("CRYPTOMIT", "Born to win, built to collect.", "来财", "@keyframes"):
        if item not in hero:
            raise SystemExit(f"hero is missing {item}")
    board = (ASSETS / "board-dark.svg").read_text(encoding="utf-8")
    for item in ("LAST SYNCED", "UTC+4 (DUBAI)", "PROJECTS", "COMMITS", "BUILDS", "UPGRADES", "SHIPPED", "28-DAY"):
        if item not in board:
            raise SystemExit(f"board is missing {item}")
    music = (ASSETS / "music-dark.svg").read_text(encoding="utf-8")
    if "LAILA LAILA LAILA" not in music or "NOW PLAYING" not in music:
        raise SystemExit("music bar is missing its label")
    print(
        "profile "
        f"projects={stats['projects']} commits={stats['commits']} builds={stats['builds']} "
        f"upgrades={stats['upgrades']} shipped={stats['shipped']} "
        f"velocity={stats['percent']}% week={stats['week']}"
    )
    return stats


if __name__ == "__main__":
    build()
