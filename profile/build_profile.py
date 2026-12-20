#!/usr/bin/env python3
"""Draw the single Cryptomit profile plate.

Stdlib only. Reads aggregate GitHub counts and writes one dark plate and one
light plate. Private repository names, client names, and build details are
never requested into the artwork, never written to disk, and never printed.
Only aggregate counts leave the network calls.
"""

from __future__ import annotations

import base64
import json
import os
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

from letterforms import SEAL  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SEED_PATH = Path(__file__).resolve().parent / "stats.json"
DUBAI = timezone(timedelta(hours=4))

WIDTH = 830
HEIGHT = 220

STALE_ART = (
    "hero-dark.svg",
    "hero-light.svg",
    "board-dark.svg",
    "board-light.svg",
    "music-dark.svg",
    "music-light.svg",
)

THEMES = {
    "dark": {
        "card": "#161b22",
        "line": "#30363d",
        "ink": "#f0f6fc",
        "motto": "#c9d1d9",
        "muted": "#8b949e",
        "gold": "#d4af37",
        "track": "#21262d",
        "seal": "#c44536",
        "seal_ink": "#161b22",
        "avatar": "#21262d",
        "avatar_ink": "#484f58",
        "dots": ("#30363d", "#6b5424", "#8f7030", "#c4a24e", "#d4af37"),
        "today": "#f0f6fc",
    },
    "light": {
        "card": "#f6f8fa",
        "line": "#d0d7de",
        "ink": "#1f2328",
        "motto": "#424a53",
        "muted": "#656d76",
        "gold": "#9a7b2c",
        "track": "#d8dee4",
        "seal": "#c44536",
        "seal_ink": "#f6f8fa",
        "avatar": "#eaeef2",
        "avatar_ink": "#afb8c1",
        "dots": ("#c5ced6", "#e4d3a8", "#c9ae68", "#a88834", "#9a7b2c"),
        "today": "#1f2328",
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
    total = base + max(0, delta)
    # A seeded "12+" is a floor, not an exact census. Keep the plus as it grows.
    if plus:
        return f"{total}+"
    return f"{total:,}"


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
        "live": format_int(seed["live_shipped"] + deltas["dispatches"]),
        "series": series,
        "percent": percent,
    }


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
    path = ASSETS / "portrait.jpg"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def seal_group(fill: str) -> str:
    """来财, knocked out of a small vermilion plaque. Design space is 112×150."""
    blocks = []
    boxes = (("来", 26, 18, 60), ("财", 26, 80, 58))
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


def style_block() -> str:
    return """<style>
      text {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif;
      }
      .ring, .drift, .core, .gleam, .orbit {
        transform-box: fill-box;
        transform-origin: center;
      }
      .ring { animation: ring 12s ease-out infinite; }
      .ring-b { animation-delay: -4s; }
      .ring-c { animation-delay: -8s; }
      .orbit { animation: orbit 22s linear infinite; }
      .drift { animation: drift 7.5s ease-in-out infinite; }
      .core { animation: core 4.8s ease-in-out infinite; }
      .gleam { animation: gleam 3.6s ease-in-out infinite; }
      @keyframes ring {
        0% { transform: scale(0.84); opacity: 0; }
        28% { opacity: 0.7; }
        100% { transform: scale(1.05); opacity: 0; }
      }
      @keyframes orbit { to { stroke-dashoffset: -120; } }
      @keyframes drift {
        0%, 100% { transform: translate(0px, 0px); opacity: 0.28; }
        50% { transform: translate(1.4px, -1.8px); opacity: 0.9; }
      }
      @keyframes core {
        0%, 100% { opacity: 0.45; }
        50% { opacity: 1; }
      }
      @keyframes gleam {
        0% { transform: translateX(-64px); opacity: 0; }
        16% { opacity: 1; }
        84% { opacity: 0.85; }
        100% { transform: translateX(520px); opacity: 0; }
      }
      @media (prefers-reduced-motion: reduce) {
        .ring, .drift, .core, .gleam, .orbit { animation: none; }
      }
    </style>"""


def portrait_markup(theme: dict, photo: str | None) -> str:
    x, y, size, radius = 28, 58, 104, 14
    cx = x + size / 2
    parts = [
        f'<clipPath id="face"><rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{radius}"/></clipPath>'
    ]
    if photo:
        parts.append(
            f'<image href="{photo}" x="{x}" y="{y}" width="{size}" height="{size}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#face)"/>'
        )
    else:
        parts.append(
            f'<g clip-path="url(#face)">'
            f'<rect x="{x}" y="{y}" width="{size}" height="{size}" fill="{theme["avatar"]}"/>'
            f'<circle cx="{fnum(cx)}" cy="{y + 40}" r="14" fill="{theme["avatar_ink"]}"/>'
            f'<ellipse cx="{fnum(cx)}" cy="{y + 78}" rx="22" ry="16" fill="{theme["avatar_ink"]}"/>'
            f"</g>"
        )
    parts.append(
        f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{size - 1}" height="{size - 1}" rx="{radius}" '
        f'fill="none" stroke="{theme["line"]}" stroke-width="1"/>'
    )
    return "".join(parts)


def meter(theme: dict, percent: int) -> str:
    x, y, width, height = 156, 126, 468, 4.5
    fill = 0 if percent <= 0 else max(height, width * percent / 100)
    return f"""<clipPath id="meter"><rect x="{x}" y="{y}" width="{fnum(fill)}" height="{height}" rx="2.25"/></clipPath>
  <rect x="{x}" y="{y}" width="{width}" height="{height}" rx="2.25" fill="{theme["track"]}"/>
  <g clip-path="url(#meter)">
    <rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{theme["gold"]}"/>
    <rect class="gleam" x="{x}" y="{y}" width="56" height="{height}" fill="url(#gleam)" opacity="0"/>
  </g>"""


def dots(theme: dict, series: list[int]) -> str:
    radius, pitch = 1.65, 6.1
    cy = 155.5
    x0 = 156 + radius
    parts = []
    for index, count in enumerate(series):
        cx = x0 + index * pitch
        fill = theme["dots"][level_for(count)]
        stroke = ""
        if index == len(series) - 1:
            stroke = f' stroke="{theme["today"]}" stroke-width="0.6"'
        parts.append(
            f'<circle cx="{fnum(cx)}" cy="{cy}" r="{radius}" fill="{fill}"{stroke}/>'
        )
    return "".join(parts)


def cosmos(theme: dict) -> str:
    gold = theme["gold"]
    stars = (
        (-26, -12, 0.95, "0s"),
        (22, -15, 0.8, "-1.4s"),
        (30, 7, 1.05, "-2.8s"),
        (8, 18, 0.7, "-0.7s"),
        (-20, 14, 0.85, "-3.6s"),
        (-4, -20, 0.65, "-2.1s"),
    )
    points = []
    for sx, sy, sr, delay in stars:
        points.append(
            f'<circle class="drift" cx="{sx}" cy="{sy}" r="{sr}" fill="{gold}" opacity="0.55" '
            f'style="animation-delay:{delay}"/>'
        )
    return f"""<g transform="translate(760,110)">
    <ellipse class="ring" cx="0" cy="0" rx="36" ry="21" fill="none" stroke="{gold}" stroke-width="0.7" opacity="0.34" vector-effect="non-scaling-stroke"/>
    <ellipse class="ring ring-b" cx="0" cy="0" rx="25" ry="14.5" fill="none" stroke="{gold}" stroke-width="0.7" opacity="0.42" vector-effect="non-scaling-stroke"/>
    <ellipse class="ring ring-c" cx="0" cy="0" rx="14" ry="8" fill="none" stroke="{gold}" stroke-width="0.75" opacity="0.55" vector-effect="non-scaling-stroke"/>
    <ellipse class="orbit" cx="0" cy="0" rx="36" ry="21" fill="none" stroke="{gold}" stroke-width="0.8" stroke-dasharray="1.4 11" stroke-linecap="round" opacity="0.5" vector-effect="non-scaling-stroke"/>
    {"".join(points)}
    <circle class="core" cx="0" cy="0" r="1.35" fill="{gold}"/>
  </g>"""


def chop(theme: dict) -> str:
    return (
        '<g transform="translate(372,104) rotate(-8)" aria-label="来财">'
        '<g transform="translate(-9.71,-13) scale(0.17333)">'
        f'<rect width="112" height="150" rx="4" fill="{theme["seal"]}"/>'
        f'{seal_group(theme["seal_ink"])}'
        "</g></g>"
    )


def plate(theme: dict, stats: dict, photo: str | None) -> str:
    line = (
        f'{stats["projects"]} projects · {stats["commits"]} commits · '
        f'{stats["builds"]} builds · {stats["upgrades"]} upgrades · {stats["live"]} live'
    )
    desc = (
        f"nelson, @cryptomit. Born to win, built to collect. Vermilion chop 来财. "
        f"Aggregate shipping only: {line}."
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img">
  <title>nelson. born to win, built to collect.</title>
  <desc>{desc}</desc>
  {style_block()}
  <defs>
    <linearGradient id="gleam" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    {portrait_markup(theme, photo).split("</clipPath>")[0]}</clipPath>
  </defs>
  <rect width="{WIDTH}" height="{HEIGHT}" rx="10" fill="{theme["card"]}"/>
  <rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="10" fill="none" stroke="{theme["line"]}"/>
  {portrait_markup(theme, photo).split("</clipPath>", 1)[1]}
  <text x="156" y="84" fill="{theme["ink"]}" font-size="22" font-weight="600">nelson</text>
  <text x="236" y="84" fill="{theme["muted"]}" font-size="14">@cryptomit</text>
  <text x="156" y="110" fill="{theme["motto"]}" font-size="14">Born to win, built to collect.</text>
  {chop(theme)}
  {meter(theme, int(stats["percent"]))}
  {dots(theme, stats["series"])}
  <text x="338" y="160" fill="{theme["muted"]}" font-size="13">{line}</text>
  {cosmos(theme)}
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
    if f'width="{WIDTH}"' not in text or f'height="{HEIGHT}"' not in text:
        raise SystemExit(f"{path.name} is not the {WIDTH}×{HEIGHT} plate")
    for item in (
        "nelson",
        "@cryptomit",
        "Born to win, built to collect.",
        "来财",
        "projects ·",
        "commits ·",
        "builds ·",
        "upgrades ·",
        " live",
        "@keyframes",
    ):
        if item not in text:
            raise SystemExit(f"{path.name} is missing {item}")
    if (ASSETS / "portrait.jpg").is_file() and "data:image/jpeg;base64," not in text:
        raise SystemExit(f"{path.name} is missing the inlined portrait")
    ET.fromstring(text.encode("utf-8"))


def validate_readme() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    required = (
        'media="(prefers-color-scheme: dark)"',
        'srcset="assets/profile-dark.svg"',
        'src="assets/profile-light.svg"',
        'width="830"',
        "**now playing:** [laila laila laila](https://www.youtube.com/watch?v=k70P9keuKAo)",
        "**say hi** on [x](https://x.com/crypto_mit)",
    )
    for item in required:
        if item not in readme:
            raise SystemExit(f"README.md is missing {item}")
    for stale in ("hero-", "board-", "music-", "open.spotify.com", "x.com/Cryptomit"):
        if stale in readme:
            raise SystemExit(f"README.md still references {stale}")


def build() -> dict:
    now = datetime.now(DUBAI).replace(second=0, microsecond=0)
    seed = load_seed()
    before = json.dumps(seed.get("baseline") or {}, sort_keys=True)
    stats = gather(seed, now)
    after = json.dumps(seed.get("baseline") or {}, sort_keys=True)
    if after != before:
        write_seed(seed)
    if len(stats["series"]) != 28:
        raise SystemExit("activity rail must cover 28 days")
    ASSETS.mkdir(parents=True, exist_ok=True)
    for name in STALE_ART:
        stale = ASSETS / name
        if stale.exists():
            stale.unlink()
    photo = portrait_data()
    for name, theme in THEMES.items():
        path = ASSETS / f"profile-{name}.svg"
        path.write_text(plate(theme, stats, photo))
        validate(path)
    validate_readme()
    line = (
        f'{stats["projects"]} projects · {stats["commits"]} commits · '
        f'{stats["builds"]} builds · {stats["upgrades"]} upgrades · {stats["live"]} live'
    )
    print(f"profile {line} week={stats['percent']}%")
    return stats


if __name__ == "__main__":
    build()
