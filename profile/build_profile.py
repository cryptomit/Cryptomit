#!/usr/bin/env python3
"""Draw the Cryptomit profile plate.

One compact horizontal SVG for dark and one for light, plus the two-line
README. Python 3 standard library only.

Privacy: repository names, client names, and build logs never enter the
artwork, the README, or stdout. Network calls are reduced to aggregate
counts before anything is drawn.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SEED_PATH = Path(__file__).resolve().parent / "stats.json"
README_PATH = ROOT / "README.md"
DUBAI = timezone(timedelta(hours=4))

PLATE_W = 830
PLATE_H = 222

# Seal outlines, 来 above 财. Knocked out of the vermilion chop so the
# plate never depends on a CJK font.
SEAL = {
    '来': ('M32 383H749L829 482Q829 482 843.5 471Q858 460 880.5 443Q903 426 927.5 407Q952 388 972 371Q968 355 943 355H40ZM73 679H720L798 776Q798 776 812 765.5Q826 755 848 738Q870 721 894 702.5Q918 684 938 667Q937 659 928.5 655Q920 651 909 651H81ZM421 854 606 836Q605 826 597.5 818.5Q590 811 569 808V-45Q569 -52 550.5 -64Q532 -76 504.5 -85.5Q477 -95 449 -95H421ZM354 383H524V367Q459 229 331.5 124.5Q204 20 26 -46L18 -35Q97 16 162.5 85Q228 154 277 231Q326 308 354 383ZM571 383Q599 332 643.5 289.5Q688 247 742.5 213.5Q797 180 858 157Q919 134 980 121L978 109Q938 99 908.5 65.5Q879 32 867 -21Q787 18 728.5 73.5Q670 129 629 205Q588 281 561 378ZM189 638Q266 618 308.5 587.5Q351 557 365 524.5Q379 492 372.5 463.5Q366 435 344.5 418Q323 401 293.5 403Q264 405 234 432Q233 468 225.5 503Q218 538 206 571.5Q194 605 181 634ZM676 643 853 574Q849 564 838.5 559Q828 554 811 555Q767 508 715 468Q663 428 612 401L602 408Q620 451 640 515.5Q660 580 676 643Z', (18, -95, 980, 854)),
    '财': ('M289 220Q365 194 408 159Q451 124 467 88.5Q483 53 479 22.5Q475 -8 456 -26.5Q437 -45 410 -45Q383 -45 353 -19Q351 21 340 62.5Q329 104 313 143Q297 182 280 215ZM813 579Q777 425 690.5 301.5Q604 178 471 89L461 98Q511 162 548 245Q585 328 610.5 418.5Q636 509 650 595H813ZM888 839Q887 828 878.5 821Q870 814 851 811V64Q851 16 839.5 -17.5Q828 -51 790.5 -70.5Q753 -90 676 -97Q673 -62 668 -37.5Q663 -13 650 3Q637 20 618.5 31.5Q600 43 559 50V63Q559 63 575.5 62Q592 61 615 60Q638 59 658.5 58Q679 57 688 57Q700 57 704.5 61Q709 65 709 73V856ZM901 693Q901 693 911 682Q921 671 936.5 654Q952 637 967.5 618.5Q983 600 995 584Q994 576 986.5 572Q979 568 969 568H496L488 596H846ZM370 631Q367 621 358 614.5Q349 608 331 608Q329 496 326 402.5Q323 309 311 232.5Q299 156 269 95Q239 34 184.5 -12Q130 -58 41 -91L29 -76Q105 -25 145 41.5Q185 108 201 196Q217 284 219 399Q221 514 221 662ZM75 803 201 755H353L410 821L518 737Q513 730 504 725Q495 720 478 717V269Q478 265 451 252.5Q424 240 378 240H357V727H190V244Q190 238 165 226.5Q140 215 96 215H75V755Z', (29, -97, 995, 856)),
}

STALE_ART = (
    "hero-dark.svg",
    "hero-light.svg",
    "board-dark.svg",
    "board-light.svg",
    "music-dark.svg",
    "music-light.svg",
)

README = """<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/profile-dark.svg">
  <img alt="nelson. born to win, built to collect." src="assets/profile-light.svg" width="830">
</picture>

**now playing:** [laila laila laila](https://www.youtube.com/watch?v=k70P9keuKAo) · auto-updated from shipping activity

**say hi** on [x](https://x.com/crypto_mit)
"""

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "ink": "#ffffff",
        "soft": "#c9d1d9",
        "muted": "#8b949e",
        "gold": "#d4af37",
        "gold_deep": "#9a7b2c",
        "track": "#21262d",
        "star": "#f0f6fc",
        "dot": ("#3d444d", "#5c4a28", "#8a6d32", "#b8923e", "#d4af37"),
        "seal": "#c23a2b",
    },
    "light": {
        "bg": "#ffffff",
        "surface": "#f6f8fa",
        "border": "#d0d7de",
        "ink": "#1f2328",
        "soft": "#424a53",
        "muted": "#656d76",
        "gold": "#9a7b2c",
        "gold_deep": "#7d6422",
        "track": "#eaeef2",
        "star": "#1f2328",
        "dot": ("#d0d7de", "#e4d7b4", "#c4a86a", "#ab8d45", "#9a7b2c"),
        "seal": "#c23a2b",
    },
}


def fnum(n: float) -> str:
    text = f"{n:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def load_seed() -> dict:
    if SEED_PATH.is_file():
        data = json.loads(SEED_PATH.read_text())
    else:
        data = {}
    return {
        "projects": int(data.get("projects", 4)),
        "commits": str(data.get("commits", "12+")),
        "builds": int(data.get("builds", 20)),
        "upgrades": int(data.get("upgrades", 9)),
        "live_shipped": int(data.get("live_shipped", 2)),
        "weekly_goal": int(data.get("weekly_goal", 7) or 7),
        "baseline": data.get("baseline") if isinstance(data.get("baseline"), dict) else {},
    }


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
    return int(data["total_count"])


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


def activity_series(owner: str, token: str | None, today, offline: bool):
    start = today - timedelta(days=27)
    counts = None
    if not offline and token:
        counts = calendar_graphql(owner, token, start, today)
    if counts is None and not offline:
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
    series = activity_series(owner, None if offline else token, today, offline)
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
    }


def counter_line(stats: dict) -> str:
    return (
        f"{stats['projects']} projects · {stats['commits']} commits · "
        f"{stats['builds']} builds · {stats['upgrades']} upgrades · "
        f"{stats['shipped']} live"
    )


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


def portrait_data() -> str | None:
    """Base64-inline assets/portrait.jpg whenever that file is present.

    The source HEIC is not read here. A 240×240 JPEG dropped at
    assets/portrait.jpg is embedded on the next run. Without it, the plate
    draws a neutral silhouette.
    """
    path = ASSETS / "portrait.jpg"
    if not path.is_file() or path.stat().st_size <= 0:
        return None
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def chop(x: float, y: float, size: float, plate: str, vermilion: str) -> str:
    """来 over 财, knocked out of a small vermilion square."""
    pad = size * 0.08
    inner = size - pad * 2
    slot = inner / 2
    parts = [
        "<title>来财</title>",
        f'<rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(size)}" height="{fnum(size)}" '
        f'rx="1.4" fill="{vermilion}"/>',
    ]
    for row, ch in enumerate(("来", "财")):
        path, (x0, y0, x1, y1) = SEAL[ch]
        gw, gh = x1 - x0, y1 - y0
        scale = (slot * 0.9) / max(gw, gh)
        drawn_w = gw * scale
        drawn_h = gh * scale
        slot_x = x + pad
        slot_y = y + pad + row * slot
        tx = slot_x + (inner - drawn_w) / 2 - x0 * scale
        ty = slot_y + (slot - drawn_h) / 2 + y1 * scale
        parts.append(
            f'<g transform="translate({fnum(tx)},{fnum(ty)}) scale({scale:.5f},{-scale:.5f})">'
            f'<path d="{path}" fill="{plate}"/></g>'
        )
    return "<g>" + "".join(parts) + "</g>"


def silhouette(cx: float, cy: float, muted: str) -> str:
    """Neutral monochrome bust. No monogram."""
    head_y = cy - 18
    crest = head_y + 10
    return (
        f'<circle cx="{fnum(cx)}" cy="{fnum(head_y)}" r="15" fill="{muted}" fill-opacity="0.8"/>'
        f'<path d="M{fnum(cx - 36)} {fnum(cy + 62)} '
        f'C{fnum(cx - 30)} {fnum(crest + 18)},{fnum(cx - 17)} {fnum(crest)},{fnum(cx)} {fnum(crest)} '
        f'C{fnum(cx + 17)} {fnum(crest)},{fnum(cx + 30)} {fnum(crest + 18)},{fnum(cx + 36)} {fnum(cy + 62)} Z" '
        f'fill="{muted}" fill-opacity="0.8"/>'
    )


def style_block() -> str:
    return """<style>
      text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }
      .ring, .spin, .drift { transform-box: fill-box; transform-origin: center; }
      .ring1 { transform: scale(0.34); opacity: 0.28; }
      .ring2 { transform: scale(0.58); opacity: 0.2; }
      .ring3 { transform: scale(0.84); opacity: 0.12; }
      .shimmer { opacity: 0; }
      @keyframes expand {
        0% { transform: scale(0.2); opacity: 0; }
        18% { opacity: 0.4; }
        100% { transform: scale(1); opacity: 0; }
      }
      @keyframes spin { to { transform: rotate(360deg); } }
      @keyframes drift0 {
        0%, 100% { transform: translate(0px, 0px); }
        50% { transform: translate(2.2px, -1.6px); }
      }
      @keyframes drift1 {
        0%, 100% { transform: translate(0px, 0px); }
        50% { transform: translate(-1.8px, 1.5px); }
      }
      @keyframes drift2 {
        0%, 100% { transform: translate(0px, 0px); }
        50% { transform: translate(1.1px, 2px); }
      }
      @keyframes shimmer {
        0% { transform: translateX(-32px); opacity: 0; }
        18% { opacity: 0.55; }
        82% { opacity: 0.35; }
        100% { transform: translateX(390px); opacity: 0; }
      }
      .motion.ring1 { animation: expand 9.2s ease-out infinite; }
      .motion.ring2 { animation: expand 9.2s ease-out -3.05s infinite; }
      .motion.ring3 { animation: expand 9.2s ease-out -6.1s infinite; }
      .motion.spin1 { animation: spin 46s linear infinite; }
      .motion.spin2 { animation: spin 68s linear infinite reverse; }
      .motion.d0 { animation: drift0 8.4s ease-in-out infinite; }
      .motion.d1 { animation: drift1 10.6s ease-in-out infinite; }
      .motion.d2 { animation: drift2 12.2s ease-in-out infinite; }
      .motion.shimmer { animation: shimmer 3.6s ease-in-out infinite; }
      @media (prefers-reduced-motion: reduce) {
        .motion { animation: none !important; }
      }
    </style>"""


def cosmos(cx: float, cy: float, theme: dict) -> str:
    """Thin expanding rings, two quiet orbits, a few drifting stars."""
    gold = theme["gold"]
    star = theme["star"]
    parts = [
        f'<g transform="translate({fnum(cx)},{fnum(cy)})">',
        f'<circle r="8" fill="none" stroke="{gold}" stroke-width="0.6" opacity="0.35"/>',
        f'<circle class="ring ring1 motion" r="42" fill="none" stroke="{gold}" stroke-width="0.65"/>',
        f'<circle class="ring ring2 motion" r="42" fill="none" stroke="{gold}" stroke-width="0.65"/>',
        f'<circle class="ring ring3 motion" r="42" fill="none" stroke="{gold}" stroke-width="0.65"/>',
    ]
    orbits = (
        (46, 15, -22, "spin1", gold, 0.38),
        (31, 21, 28, "spin2", theme["muted"], 0.45),
    )
    for rx, ry, angle, klass, stroke, opacity in orbits:
        parts.append(f'<g class="spin {klass} motion">')
        parts.append(f'<g transform="rotate({angle})">')
        parts.append(
            f'<ellipse rx="{rx}" ry="{ry}" fill="none" stroke="{stroke}" '
            f'stroke-width="0.6" opacity="{opacity}"/>'
        )
        parts.append(
            f'<circle cx="{rx}" cy="0" r="1.15" fill="{gold}" opacity="0.8"/>'
        )
        parts.append("</g></g>")
    stars = (
        (-20, -28, 0.9, 0.5, "d0", False),
        (26, -20, 0.6, 0.38, "d1", False),
        (16, 24, 0.75, 0.7, "d2", True),
        (-28, 14, 0.55, 0.42, "d1", False),
        (34, 6, 0.95, 0.28, "d0", False),
    )
    for dx, dy, radius, opacity, klass, warm in stars:
        fill = gold if warm else star
        parts.append(
            f'<circle class="drift {klass} motion" cx="{dx}" cy="{dy}" r="{radius}" '
            f'fill="{fill}" opacity="{opacity}"/>'
        )
    parts.append(f'<circle r="1.45" fill="{gold}"/>')
    parts.append("</g>")
    return "".join(parts)


def meter(x: float, y: float, width: float, height: float, percent: int, theme: dict) -> str:
    fill_w = 0 if percent <= 0 else max(height, width * percent / 100)
    return f"""<defs>
    <linearGradient id="meter" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{theme["gold_deep"]}"/>
      <stop offset="100%" stop-color="{theme["gold"]}"/>
    </linearGradient>
    <linearGradient id="shine" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="meterclip">
      <rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(fill_w)}" height="{fnum(height)}" rx="{fnum(height / 2)}"/>
    </clipPath>
  </defs>
  <rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(width)}" height="{fnum(height)}" rx="{fnum(height / 2)}" fill="{theme["track"]}"/>
  <g clip-path="url(#meterclip)">
    <rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(width)}" height="{fnum(height)}" fill="url(#meter)"/>
    <rect class="shimmer motion" x="{fnum(x)}" y="{fnum(y)}" width="28" height="{fnum(height)}" fill="url(#shine)"/>
  </g>"""


def day_rail(x: float, y: float, width: float, series: list[int], theme: dict) -> str:
    count = len(series)
    step = width / count
    dots = []
    for index, value in enumerate(series):
        cx = x + step * index + step / 2
        level = level_for(value)
        radius = 2.05 if index == count - 1 and value else 1.55
        dots.append(
            f'<circle cx="{fnum(cx)}" cy="{fnum(y)}" r="{radius}" fill="{theme["dot"][level]}"/>'
        )
    return "".join(dots)


def profile_svg(theme: dict, stats: dict, photo: str | None) -> str:
    t = theme
    line = counter_line(stats)
    # Lockup. The circle is the vertical spine; type sits inside its span.
    cx, cy, radius = 74, 111, 52
    text_x = 148
    name_y = 84
    tag_y = 108
    # Locked width so the chop sits just after the sentence in every sans.
    tag_w = 176
    bar_x, bar_y, bar_w, bar_h = 148, 128, 364, 4.5
    dot_y = 146
    count_y = 168
    seal_size = 24
    seal_x, seal_y = text_x + tag_w + 12, 88
    cosmos_x, cosmos_y = 746, 111
    portrait = (
        f'<image href="{photo}" x="{fnum(cx - radius + 1)}" y="{fnum(cy - radius + 1)}" '
        f'width="{fnum((radius - 1) * 2)}" height="{fnum((radius - 1) * 2)}" '
        f'preserveAspectRatio="xMidYMid slice" clip-path="url(#face)"/>'
        if photo
        else silhouette(cx, cy, t["muted"])
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{PLATE_W}" height="{PLATE_H}" viewBox="0 0 {PLATE_W} {PLATE_H}" role="img">
  <title>nelson. born to win, built to collect.</title>
  <desc>Aggregate counts only. {esc(line)}.</desc>
  {style_block()}
  <defs>
    <clipPath id="face">
      <circle cx="{cx}" cy="{cy}" r="{radius - 1}"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="{PLATE_W - 1}" height="{PLATE_H - 1}" rx="6" fill="{t["bg"]}" stroke="{t["border"]}"/>
  {cosmos(cosmos_x, cosmos_y, t)}
  <circle cx="{cx}" cy="{cy}" r="{radius}" fill="{t["surface"]}"/>
  <g clip-path="url(#face)">{portrait}</g>
  <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="{t["border"]}" stroke-width="1"/>
  <text x="{text_x}" y="{name_y}" fill="{t["ink"]}" font-size="22" font-weight="600" letter-spacing="-0.02em">nelson<tspan fill="{t["muted"]}" font-size="13" font-weight="400" letter-spacing="0" dx="12" dy="-2">@cryptomit</tspan></text>
  <text x="{text_x}" y="{tag_y}" fill="{t["soft"]}" font-size="13" textLength="{tag_w}" lengthAdjust="spacing">Born to win, built to collect.</text>
  {chop(seal_x, seal_y, seal_size, t["bg"], t["seal"])}
  {meter(bar_x, bar_y, bar_w, bar_h, int(stats["percent"]), t)}
  {day_rail(bar_x, dot_y, bar_w, stats["series"], t)}
  <text x="{text_x}" y="{count_y}" fill="{t["muted"]}" font-size="12">{esc(line)}</text>
</svg>
"""


def validate(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if re.search(r"<\s*script\b", text, re.I):
        raise SystemExit(f"{path.name} contains a script tag")
    if re.search(r"\son[a-z]+\s*=", text, re.I):
        raise SystemExit(f"{path.name} contains an event handler")
    if "javascript:" in text.lower():
        raise SystemExit(f"{path.name} contains a javascript URL")
    root = ET.fromstring(text.encode("utf-8"))
    if root.get("width") != str(PLATE_W):
        raise SystemExit(f"{path.name} width is {root.get('width')}")
    height = float(root.get("height") or 0)
    if not 215 <= height <= 230:
        raise SystemExit(f"{path.name} height {height} is outside 215–230")
    for item in (
        "nelson",
        "@cryptomit",
        "Born to win, built to collect.",
        "来财",
        "projects ·",
        "commits ·",
        "builds ·",
        "upgrades ·",
        "live",
        "@keyframes",
        "prefers-reduced-motion",
    ):
        if item not in text:
            raise SystemExit(f"{path.name} is missing {item}")
    for banned in ("CRYPTOMIT", "LAST SYNCED", "NOW PLAYING", "DUBAI", "<script"):
        if banned in text:
            raise SystemExit(f"{path.name} still contains {banned}")


def build() -> dict:
    if "来" not in SEAL or "财" not in SEAL:
        raise SystemExit("seal outlines are missing")
    now = datetime.now(DUBAI).replace(second=0, microsecond=0)
    seed = load_seed()
    before = json.dumps(seed.get("baseline") or {}, sort_keys=True)
    stats = gather(seed, now)
    after = json.dumps(seed.get("baseline") or {}, sort_keys=True)
    if after != before:
        write_seed(seed)
    ASSETS.mkdir(parents=True, exist_ok=True)
    for name in STALE_ART:
        stale = ASSETS / name
        if stale.exists():
            stale.unlink()
    photo = portrait_data()
    files = {
        "profile-dark.svg": profile_svg(THEMES["dark"], stats, photo),
        "profile-light.svg": profile_svg(THEMES["light"], stats, photo),
    }
    for name, svg in files.items():
        path = ASSETS / name
        path.write_text(svg)
        validate(path)
    dark = (ASSETS / "profile-dark.svg").read_text(encoding="utf-8")
    light = (ASSETS / "profile-light.svg").read_text(encoding="utf-8")
    if "#0d1117" not in dark or "#d4af37" not in dark:
        raise SystemExit("dark plate is missing its github surface or gold accent")
    if "#ffffff" not in light or "#9a7b2c" not in light or "#161b22" in light:
        raise SystemExit("light plate colors drifted")
    if photo:
        if dark.count("data:image/jpeg;base64,") != 1:
            raise SystemExit("portrait was not inlined")
    elif "<image " in dark:
        raise SystemExit("placeholder plate should not embed an image")
    README_PATH.write_text(README)
    readme = README_PATH.read_text(encoding="utf-8")
    if readme != README:
        raise SystemExit("README.md drifted")
    for item in (
        'media="(prefers-color-scheme: dark)"',
        'srcset="assets/profile-dark.svg"',
        'src="assets/profile-light.svg"',
        'width="830"',
        "**now playing:** [laila laila laila](https://www.youtube.com/watch?v=k70P9keuKAo)",
        "**say hi** on [x](https://x.com/crypto_mit)",
    ):
        if item not in readme:
            raise SystemExit(f"README.md is missing {item}")
    for banned in ("hero-", "board-", "music-"):
        if banned in readme:
            raise SystemExit(f"README.md still points at {banned}")
    print(
        "profile "
        f"projects={stats['projects']} commits={stats['commits']} builds={stats['builds']} "
        f"upgrades={stats['upgrades']} live={stats['shipped']} "
        f"week={stats['percent']}% portrait={'photo' if photo else 'silhouette'}"
    )
    return stats


if __name__ == "__main__":
    build()
