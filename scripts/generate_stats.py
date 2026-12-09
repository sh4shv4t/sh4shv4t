import json
import os
import subprocess
import urllib.request
from datetime import datetime, timezone


def get_token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    return subprocess.check_output(["gh", "auth", "token"], text=True).strip()


def graphql(query: str, token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "sh4shv4t-profile-stats",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data["data"]


def fetch_stats(username: str, token: str) -> dict:
    current_year = datetime.now(timezone.utc).year
    year_blocks = "\n".join(
        f'    y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y}-12-31T23:59:59Z") {{ '
        f"contributionCalendar {{ totalContributions }} }}"
        for y in range(2022, current_year + 1)
    )
    query = f"""
    {{
      user(login: "{username}") {{
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {{
          nodes {{
            stargazerCount
            languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{
              edges {{
                size
                node {{ name color }}
              }}
            }}
          }}
        }}
        repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, PULL_REQUEST, REPOSITORY]) {{
          totalCount
        }}
        pullRequests {{ totalCount }}
        mergedPRs: pullRequests(states: MERGED) {{ totalCount }}
        {year_blocks}
      }}
    }}
    """
    user = graphql(query, token)["user"]

    total_contributions = sum(
        user[f"y{y}"]["contributionCalendar"]["totalContributions"]
        for y in range(2022, current_year + 1)
        if f"y{y}" in user and user[f"y{y}"]
    )
    total_stars = sum(r["stargazerCount"] for r in user["repositories"]["nodes"])
    total_prs = user["pullRequests"]["totalCount"]
    merged_prs = user["mergedPRs"]["totalCount"]
    repos_contributed = user["repositoriesContributedTo"]["totalCount"]

    lang_totals: dict[str, dict] = {}
    for repo in user["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            color = edge["node"]["color"] or "#00f0ff"
            size = edge["size"]
            if name not in lang_totals:
                lang_totals[name] = {"size": 0, "color": color}
            lang_totals[name]["size"] += size

    sorted_langs = sorted(lang_totals.items(), key=lambda x: x[1]["size"], reverse=True)
    total_bytes = sum(v["size"] for _, v in sorted_langs) or 1
    top_langs = []
    for name, info in sorted_langs[:6]:
        pct = (info["size"] / total_bytes) * 100
        top_langs.append({"name": name, "pct": pct, "color": info["color"]})

    return {
        "contributions": total_contributions,
        "stars": total_stars,
        "prs": total_prs,
        "merged_prs": merged_prs,
        "repos": repos_contributed,
        "langs": top_langs,
    }


def render_svg(stats: dict) -> str:
    w, h = 820, 260
    # Neon cyberpunk palette matching dark HUD GIF
    lang_palette = ["#00f0ff", "#ff007f", "#f9f871", "#38bdf8", "#a855f7", "#22c55e"]

    # Build horizontal segmented bar (width = 756, x = 32, y = 172)
    bar_x, bar_y, bar_w, bar_h = 32, 174, 756, 12
    total_top_pct = sum(l["pct"] for l in stats["langs"]) or 100.0
    segments = []
    cur_x = float(bar_x)
    for idx, lang in enumerate(stats["langs"]):
        seg_w = (lang["pct"] / total_top_pct) * bar_w
        color = lang_palette[idx % len(lang_palette)]
        lang["hud_color"] = color
        segments.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w - 2, 2):.2f}" height="{bar_h}" rx="2" fill="{color}" />'
        )
        cur_x += seg_w

    # Legend items (2 rows x 3 cols)
    legend_items = []
    for idx, lang in enumerate(stats["langs"]):
        col = idx % 3
        row = idx // 3
        lx = 32 + col * 255
        ly = 212 + row * 22
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="4" fill="{lang["hud_color"]}" />'
            f'<text x="{lx + 16}" y="{ly}" fill="#cbd5e1" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace">'
            f'{lang["name"]} <tspan fill="#64748b">{lang["pct"]:.1f}%</tspan></text>'
        )

    kpis = [
        ("TOTAL CONTRIBUTIONS", f'{stats["contributions"]:,}', "#00f0ff"),
        ("PULL REQUESTS", f'{stats["prs"]} ({stats["merged_prs"]} merged)', "#ff007f"),
        ("REPOS CONTRIBUTED", f'{stats["repos"]}', "#f9f871"),
        ("TOTAL STARS", f'{stats["stars"]}', "#38bdf8"),
    ]
    kpi_blocks = []
    box_w = 178
    gap = 14
    for i, (label, val, accent) in enumerate(kpis):
        bx = 32 + i * (box_w + gap)
        by = 54
        kpi_blocks.append(
            f'<rect x="{bx}" y="{by}" width="{box_w}" height="74" rx="4" fill="#0f172a" stroke="#1e293b" stroke-width="1" />'
            f'<line x1="{bx}" y1="{by}" x2="{bx + 28}" y2="{by}" stroke="{accent}" stroke-width="2" />'
            f'<text x="{bx + 12}" y="{by + 24}" fill="#94a3b8" font-size="10" font-weight="600" letter-spacing="1" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace">{label}</text>'
            f'<text x="{bx + 12}" y="{by + 54}" fill="#f8fafc" font-size="19" font-weight="700" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace">{val}</text>'
        )

    return f'''<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#131c31" stroke-width="0.7" />
    </pattern>
  </defs>

  <!-- Base HUD Panel -->
  <rect width="{w}" height="{h}" rx="8" fill="#090d16" />
  <rect width="{w}" height="{h}" rx="8" fill="url(#grid)" />
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="7" stroke="#1e293b" stroke-width="1" />

  <!-- Cyberpunk Corner Brackets -->
  <path d="M 1 20 L 1 1 L 20 1" stroke="#00f0ff" stroke-width="2" fill="none" />
  <path d="M {w - 20} 1 L {w - 1} 1 L {w - 1} 20" stroke="#ff007f" stroke-width="2" fill="none" />
  <path d="M 1 {h - 20} L 1 {h - 1} L 20 {h - 1}" stroke="#ff007f" stroke-width="2" fill="none" />
  <path d="M {w - 20} {h - 1} L {w - 1} {h - 1} L {w - 1} {h - 20}" stroke="#00f0ff" stroke-width="2" fill="none" />

  <!-- Header -->
  <circle cx="36" cy="28" r="4" fill="#00f0ff" />
  <text x="48" y="32" fill="#e2e8f0" font-size="12" font-weight="700" letter-spacing="2" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace">SYSTEM TELEMETRY // SH4SHV4T</text>
  <text x="{w - 32}" y="32" text-anchor="end" fill="#64748b" font-size="11" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace">LIVE</text>

  <!-- KPI Cards -->
  {"".join(kpi_blocks)}

  <!-- Language Bar Graph -->
  <text x="32" y="160" fill="#94a3b8" font-size="11" font-weight="600" letter-spacing="1.5" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace">LANGUAGE DISTRIBUTION</text>
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="2" fill="#0f172a" />
  {"".join(segments)}
  {"".join(legend_items)}
</svg>
'''


def main() -> None:
    token = get_token()
    stats = fetch_stats("sh4shv4t", token)
    svg = render_svg(stats)
    os.makedirs("assets", exist_ok=True)
    with open("assets/hud-stats.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated assets/hud-stats.svg: {stats}")


if __name__ == "__main__":
    main()
