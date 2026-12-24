"""Refresh the public contribution table with GitHub CLI."""

import html
import json
import re
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path


USER = "Honorllq"
BEIJING = timezone(timedelta(hours=8))
NAMES = {"embeddings-benchmark/mteb": "MTEB", "stablyai/orca": "Orca"}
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


def merged_prs():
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


def pr_link(url, pr):
    number = pr["number"]
    title = html.escape(" ".join(pr["title"].splitlines()))
    # Keep the Markdown title inside one link and one table cell.
    title = title.replace("|", "&#124;").replace("\\", "&#92;")
    return f'[#{number}]({url}/pull/{number} "{title}")'


def table(items):
    projects = defaultdict(dict)
    stars = {}
    for pr in items:
        repo = pr["repository"]
        if not pr["mergedAt"] or repo["visibility"] != "PUBLIC":
            continue
        name = repo["nameWithOwner"]
        if name.split("/")[0].casefold() == USER.casefold():
            continue
        projects[name][pr["number"]] = pr
        stars[name] = repo["stargazerCount"]

    rows = ["| Project | Stars | Merged | PRs |", "| :--- | ---: | ---: | :--- |"]
    for name in sorted(projects, key=lambda n: (-len(projects[n]), -stars[n], n)):
        url = f"https://github.com/{name}"
        label = NAMES.get(name, name.split("/")[1])
        prs = projects[name]
        numbers = sorted(prs, key=lambda n: (prs[n]["mergedAt"], n), reverse=True)
        links = ", ".join(pr_link(url, prs[n]) for n in numbers)
        search = f"{url}/pulls?q=is%3Apr+is%3Amerged+author%3A{USER}"
        rows.append(
            f"| [{label}]({url}) | {stars[name]:,} | [{len(prs)}]({search}) | {links} |"
        )
    total = sum(map(len, projects.values()))
    print(f"{total} merged PRs in {len(projects)} public projects")
    if projects:
        merged_at, name, number = max(
            (pr["mergedAt"], name, number)
            for name, prs in projects.items()
            for number, pr in prs.items()
        )
        date = (
            datetime.fromisoformat(merged_at.replace("Z", "+00:00"))
            .astimezone(BEIJING)
            .date()
        )
        label = NAMES.get(name, name.split("/")[1])
        title = html.escape(" ".join(projects[name][number]["title"].splitlines()))
        title = re.sub(r"([\\`*_\[\]~])", r"\\\1", title)
        rows[:0] = [
            f"**{total} merged PR{'s' if total != 1 else ''}** across "
            f"**{len(projects)} project{'s' if len(projects) != 1 else ''}**",
            "",
            f"Latest merge · {date} (UTC+8) · [{label} #{number} · {title}]"
            f"(https://github.com/{name}/pull/{number})",
            "",
        ]
    return "\n".join(rows)


def update(readme, content):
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
        readme.write_text(updated, encoding="utf-8")


if __name__ == "__main__":
    update(Path("README.md"), table(merged_prs()))
