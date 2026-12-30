"""Refresh the public contribution table with GitHub CLI."""

import html
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


USER = "Honorllq"
BEIJING = timezone(timedelta(hours=8))
START = "<!-- contributions:start -->"
END = "<!-- contributions:end -->"
QUERY = """
query($login: String!, $endCursor: String) {
  user(login: $login) {
    pullRequests(states: MERGED, first: 100, after: $endCursor) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        id
        number
        title
        mergedAt
        repository { nameWithOwner visibility stargazerCount }
      }
    }
  }
}
"""


def merged_prs() -> list[dict]:
    result = subprocess.check_output(
        [
            "gh",
            "api",
            "graphql",
            "--paginate",
            "--slurp",
            "-f",
            f"login={USER}",
            "-f",
            f"query={QUERY}",
        ]
    )
    pages = json.loads(result)
    connections = [page["data"]["user"]["pullRequests"] for page in pages]
    items = [pr for connection in connections for pr in connection["nodes"]]
    if (
        not connections
        or connections[-1]["pageInfo"]["hasNextPage"]
        or any(page["totalCount"] != len(items) for page in connections)
        or len({pr["id"] for pr in items}) != len(items)
    ):
        raise RuntimeError("Incomplete GitHub response. Keeping the current table.")
    return items


PROJECTS = {
    "embeddings-benchmark/mteb": ("MTEB", "mteb"),
    "ludwig-ai/ludwig": ("Ludwig", "ludwig"),
    "huggingface/sentence-transformers": ("Sentence Transformers", "sentence"),
    "mlfoundations/open_clip": ("OpenCLIP", "openclip"),
    "modelscope/FunASR": ("FunASR", "funasr"),
    "ultralytics/ultralytics": ("Ultralytics", "ultralytics"),
    "openclaw/openclaw": ("OpenClaw", "openclaw"),
    "stablyai/orca": ("Orca", "orca"),
    "wenet-e2e/wenet": ("WeNet", "funasr"),
    "infiniflow/ragflow": ("RAGFlow", "mteb"),
    "ultralytics/yolov5": ("YOLOv5", "ultralytics"),
    "stas00/ml-engineering": ("ML Engineering", "sentence"),
}
VISIBLE_PROJECTS = 12


def project_info(name: str) -> tuple[str, str]:
    return PROJECTS.get(name, (name.split("/")[1], "crystal"))


def group_projects(items: list[dict]) -> dict[str, dict[int, dict]]:
    projects = defaultdict(dict)
    for pr in items:
        repo = pr["repository"]
        if not pr["mergedAt"] or repo["visibility"] != "PUBLIC":
            continue
        name = repo["nameWithOwner"]
        if name.split("/")[0].casefold() != USER.casefold():
            projects[name][pr["number"]] = pr
    return dict(projects)


def local_date(pr: dict) -> date:
    return (
        datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00"))
        .astimezone(BEIJING)
        .date()
    )


def icon(name: str, size: int) -> str:
    return f'<picture><img src="./assets/icons/{name}.svg" width="{size}" align="absmiddle" alt=""></picture>'


def project_row(name: str, prs: dict[int, dict]) -> str:
    label, badge = project_info(name)
    url = f"https://github.com/{name}"
    search = f"{url}/pulls?q=is%3Apr+is%3Amerged+author%3A{USER}"
    ordered = sorted(
        prs.values(), key=lambda p: (p["mergedAt"], p["number"]), reverse=True
    )
    stars = ordered[0]["repository"]["stargazerCount"]
    links = []
    for pr in ordered:
        title = html.escape(" ".join(pr["title"].splitlines()))
        number = pr["number"]
        links.append(f'<a href="{url}/pull/{number}">#{number}</a> {title}')
    count = len(links)
    heading = f"{icon('merge', 15)} <strong>{count} PR{'s' if count > 1 else ''}</strong> merged"
    if count > 1:
        history = "".join(f"<div>{link}</div>" for link in links[1:])
        detail = (
            f"<details><summary>{heading}<br>{links[0]}</summary>"
            f'{history}<a href="{search}">All {count} merged PRs ↗</a></details>'
        )
    else:
        detail = f"{heading}<br>{links[0]}"
    return (
        "  <tr>\n"
        f'    <td valign="middle"><a href="{url}">{icon(badge, 26)} '
        f"<strong>{html.escape(label)}</strong></a></td>\n"
        f'    <td align="right">{icon("star", 15)}&#160;{stars:,}</td>\n'
        f'    <td valign="middle">{detail}</td>\n'
        "  </tr>"
    )


def project_table(rows: list[str]) -> str:
    return "\n".join(
        [
            "<table>",
            '  <thead><tr><th align="left" width="205">Project</th>'
            '<th align="right" width="115">Stars</th>'
            '<th align="left" width="530">Merged pull requests</th></tr></thead>',
            "  <tbody>",
            *rows,
            "  </tbody>",
            "</table>",
        ]
    )


def table(projects: dict[str, dict[int, dict]]) -> str:
    if not projects:
        return "No public pull requests merged yet."
    total = sum(map(len, projects.values()))
    _, name, number = max(
        (pr["mergedAt"], name, number)
        for name, prs in projects.items()
        for number, pr in prs.items()
    )
    latest = projects[name][number]
    label = project_info(name)[0]
    title = html.escape(" ".join(latest["title"].splitlines()))
    title = re.sub(r"([\\`*_\[\]~])", r"\\\1", title)
    overview = [
        f"**{total} merged PR{'s' if total != 1 else ''}** across "
        f"**{len(projects)} project{'s' if len(projects) != 1 else ''}** · "
        f"[Repositories](https://github.com/{USER}?tab=repositories&type=source)",
        f"Latest merge · {local_date(latest)} (UTC+8) · [{label} #{number} · {title}]"
        f"(https://github.com/{name}/pull/{number})",
    ]
    stars = {
        n: max(p["repository"]["stargazerCount"] for p in ps.values())
        for n, ps in projects.items()
    }
    names = sorted(projects, key=lambda n: (-stars[n], n))
    featured = [n for n in PROJECTS if n in projects]
    featured = (featured + [n for n in names if n not in PROJECTS])[:VISIBLE_PROJECTS]
    archive = [n for n in names if n not in featured]
    overview.append(project_table([project_row(n, projects[n]) for n in featured]))
    if archive:
        heading = f"{len(archive)} more project{'s' if len(archive) != 1 else ''}"
        overview.extend(
            [
                f"<details>\n<summary><strong>{heading}</strong></summary>",
                project_table([project_row(n, projects[n]) for n in archive]),
                "</details>",
            ]
        )
    return "\n\n".join(overview)


def activity(projects: dict[str, dict[int, dict]]) -> str:
    """Plot a stable 28-day window ending at the most recent public merge."""
    days = Counter(local_date(pr) for ps in projects.values() for pr in ps.values())
    template = Path(__file__).with_name("activity.svg.in").read_text(encoding="utf-8")
    if not days:
        return (
            template.replace("{summary}", "No public merges")
            .replace("{chart}", "")
            .replace("{window}", "")
        )
    end = max(days)
    dates = [end - timedelta(days=i) for i in reversed(range(28))]
    total = sum(days[d] for d in dates)
    peak = max(days[d] for d in dates)
    bars = []
    for i, d in enumerate(dates):
        count = days[d]
        height = round(count * 96 / peak, 2)
        x = 360 + 21 * i
        fill = "#ffd680" if count == peak else "url(#bar)"
        bars.append(
            f"<g><title>{d} · {count}</title>"
            f'<rect x="{x}" y="154" width="14" height="3" fill="#506a93"/>'
            f'<rect x="{x}" y="{154 - height}" width="14" height="{height}" fill="{fill}"/></g>'
        )
    return (
        template.replace("{summary}", f"{total} merge{'s' if total != 1 else ''}")
        .replace("{window}", f"{dates[0]} – {end}")
        .replace("{chart}", "\n".join(bars))
    )


def update(readme: Path, content: str) -> None:
    original = readme.read_text(encoding="utf-8")
    if (
        original.count(START) != 1
        or original.count(END) != 1
        or original.index(END) < original.index(START)
    ):
        raise ValueError("Expected one contribution section in README.md")
    prefix, _, rest = original.partition(START)
    updated = prefix + START + "\n" + content + "\n" + END + rest.partition(END)[2]
    if updated != original:
        readme.write_text(updated, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    items = merged_prs()
    projects = group_projects(items)
    if not projects:
        raise RuntimeError("No public merges returned. Keeping the current profile.")
    chart = activity(projects)
    update(Path("README.md"), table(projects))
    Path("assets/activity.svg").write_text(chart, encoding="utf-8", newline="\n")
