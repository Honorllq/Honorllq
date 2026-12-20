"""Refresh the public contribution table with GitHub CLI."""

import json
import subprocess
from collections import defaultdict
from pathlib import Path


USER = "Honorllq"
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
        projects[name][pr["number"]] = pr["mergedAt"]
        stars[name] = repo["stargazerCount"]

    rows = ["| Project | Stars | Merged | PRs |", "| :--- | ---: | ---: | :--- |"]
    for name in sorted(projects, key=lambda n: (-len(projects[n]), -stars[n], n)):
        url = f"https://github.com/{name}"
        label = NAMES.get(name, name.split("/")[1])
        prs = projects[name]
        numbers = sorted(prs, key=lambda n: (prs[n], n), reverse=True)
        links = ", ".join(f"[#{n}]({url}/pull/{n})" for n in numbers)
        search = f"{url}/pulls?q=is%3Apr+is%3Amerged+author%3A{USER}"
        rows.append(
            f"| [{label}]({url}) | {stars[name]:,} | [{len(prs)}]({search}) | {links} |"
        )
    print(
        f"{sum(map(len, projects.values()))} merged PRs in {len(projects)} public projects"
    )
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
