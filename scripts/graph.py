import json
import os
import sys
import urllib.request
from pathlib import Path

CALENDAR = "contributionCalendar { totalContributions weeks { contributionDays { date weekday contributionCount contributionLevel } } }"

LAST_YEAR_QUERY = (
    "query($login: String!) { user(login: $login) { contributionsCollection { contributionYears "
    + CALENDAR
    + " } } }"
)

LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]

THEMES = {
    "dark": {
        "cells": ["#151b23", "#033a16", "#196c2e", "#2ea043", "#56d364"],
        "glow": ["#2f3b4b", "#1a7f37", "#3fb950", "#7ee787", "#b6f5c0"],
        "text": "#f0f6fc",
        "muted": "#9198a1",
        "accent": "#1f6feb",
    },
    "light": {
        "cells": ["#eff2f5", "#aceebb", "#4ac26b", "#2da44e", "#116329"],
        "glow": ["#d1d9e0", "#6fdd8b", "#2da44e", "#1a7f37", "#0b4b20"],
        "text": "#1f2328",
        "muted": "#59636e",
        "accent": "#0969da",
    },
}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAY_LABELS = {1: "Mon", 3: "Wed", 5: "Fri"}
CELL, GAP, LEFT = 10, 3, 32
HEADER, MONTH_ROW, LEGEND_ROW = 34, 20, 30
YEAR_GAP, YEAR_W, YEAR_H, YEAR_STEP = 32, 116, 32, 40
LOOP_MS, COL_MS, ROW_MS = 6000, 45, 30
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"


def graphql(query, login, token):
    body = json.dumps({"query": query, "variables": {"login": login}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": login},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode())
    if payload.get("errors") or not (payload.get("data") or {}).get("user"):
        raise SystemExit(f"GraphQL error: {payload.get('errors')}")
    return payload["data"]["user"]


def fetch_years(login, token, years):
    fields = " ".join(
        f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y}-12-31T23:59:59Z") {{ {CALENDAR} }}'
        for y in years
    )
    user = graphql(f"query($login: String!) {{ user(login: $login) {{ {fields} }} }}", login, token)
    return {str(y): user[f"y{y}"]["contributionCalendar"] for y in years}


def compact(calendar):
    return {
        "total": calendar["totalContributions"],
        "weeks": [
            [[d["date"], d["weekday"], d["contributionCount"], LEVELS.index(d["contributionLevel"])] for d in w["contributionDays"]]
            for w in calendar["weeks"]
        ],
    }


def month_labels(weeks):
    months = [int(w["contributionDays"][0]["date"][5:7]) for w in weeks]
    labels = []
    start = 0
    for col in range(1, len(months) + 1):
        if col == len(months) or months[col] != months[start]:
            if col - start >= 2:
                labels.append((start, MONTHS[months[start] - 1]))
            start = col
    return labels


def cell_rect(x, y, level, colors, delay=None):
    anim = f' class="l{level}" style="animation-delay:{delay}ms"' if delay is not None else ""
    return f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" fill="{colors[level]}"{anim}/>'


def build_svg(calendar, years, theme):
    t = THEMES[theme]
    colors = t["cells"]
    weeks = calendar["weeks"]
    pitch = CELL + GAP
    grid_w = LEFT + len(weeks) * pitch - GAP
    grid_top = HEADER + MONTH_ROW
    grid_bottom = grid_top + 7 * pitch - GAP
    years_x = grid_w + YEAR_GAP
    width = years_x + YEAR_W
    height = max(grid_bottom + LEGEND_ROW, len(years) * YEAR_STEP)

    total = calendar["totalContributions"]
    noun = "contribution" if total == 1 else "contributions"
    parts = [f'<text class="h" x="0" y="21">{total} {noun} in the last year</text>']
    for col, name in month_labels(weeks):
        parts.append(f'<text x="{LEFT + col * pitch}" y="{grid_top - 7}">{name}</text>')
    for day, name in DAY_LABELS.items():
        parts.append(f'<text x="0" y="{grid_top + day * pitch + CELL - 1}">{name}</text>')
    for col, week in enumerate(weeks):
        for day in week["contributionDays"]:
            level = LEVELS.index(day["contributionLevel"])
            delay = col * COL_MS + day["weekday"] * ROW_MS
            parts.append(cell_rect(LEFT + col * pitch, grid_top + day["weekday"] * pitch, level, colors, delay))

    legend_y = grid_bottom + 18
    legend_x = grid_w - 30 - 5 * (CELL + 4)
    parts.append(f'<text class="m" x="{legend_x - 6}" y="{legend_y + CELL - 1}" text-anchor="end">Less</text>')
    for i in range(5):
        parts.append(cell_rect(legend_x + i * (CELL + 4), legend_y, i, colors))
    parts.append(f'<text class="m" x="{legend_x + 5 * (CELL + 4) + 2}" y="{legend_y + CELL - 1}">More</text>')

    for i, year in enumerate(years):
        y = i * YEAR_STEP
        if i == 0:
            parts.append(f'<rect x="{years_x}" y="{y}" width="{YEAR_W}" height="{YEAR_H}" rx="6" fill="{t["accent"]}"/>')
        cls = "ys" if i == 0 else "y"
        parts.append(f'<text class="{cls}" x="{years_x + 16}" y="{y + 21}">{year}</text>')

    glow = t["glow"]
    keyframes = "".join(
        f"@keyframes l{i}{{0%,10%,100%{{fill:{colors[i]};transform:scale(1)}}"
        f"4%{{fill:{glow[i]};transform:scale({1.35 if i else 1})}}}}"
        for i in range(len(colors))
    )
    css = (
        f"text{{font:12px {FONT};fill:{t['text']}}}"
        f".h{{font-size:16px}}.m{{fill:{t['muted']}}}"
        f".y{{font-size:14px;fill:{t['muted']}}}.ys{{font-size:14px;fill:#fff}}"
        "rect{transform-box:fill-box;transform-origin:center}"
        f"{keyframes}"
        + "".join(f".l{i}{{animation:l{i} {LOOP_MS}ms ease-out infinite}}" for i in range(len(colors)))
        + "@media (prefers-reduced-motion:reduce){rect{animation:none}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f"<style>{css}</style>{''.join(parts)}</svg>\n"
    )


def write_atomic(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def main():
    token = os.environ.get("GITHUB_TOKEN", "")
    login = os.environ.get("GITHUB_USER", "")
    if not token or not login:
        raise SystemExit("GITHUB_TOKEN and GITHUB_USER are required")
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
    out.mkdir(parents=True, exist_ok=True)
    collection = graphql(LAST_YEAR_QUERY, login, token)["contributionsCollection"]
    years = [int(y) for y in collection["contributionYears"]]
    last_year = collection["contributionCalendar"]
    for theme in THEMES:
        write_atomic(out / f"graph-{theme}.svg", build_svg(last_year, years, theme))
    data = {
        "login": login,
        "years": years,
        "last": compact(last_year),
        "byYear": {y: compact(c) for y, c in fetch_years(login, token, years).items()},
    }
    write_atomic(out / "data.json", json.dumps(data, separators=(",", ":")))

if __name__ == "__main__":
    main()
