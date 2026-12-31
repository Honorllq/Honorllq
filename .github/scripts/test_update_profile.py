import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from update_profile import (
    END,
    START,
    activity,
    group_projects,
    merged_prs,
    table,
    update,
)


def render(items):
    return table(group_projects(items))


def page(total, *ids, more=False):
    connection = {
        "totalCount": total,
        "pageInfo": {"hasNextPage": more},
        "nodes": [{"id": node_id} for node_id in ids],
    }
    return {"data": {"user": {"pullRequests": connection}}}


def contribution(number, name="org/tool", visibility="PUBLIC", merged="2026-12-01"):
    return {
        "number": number,
        "title": f"Fix issue {number}",
        "mergedAt": merged,
        "repository": {
            "nameWithOwner": name,
            "visibility": visibility,
            "stargazerCount": 42,
        },
    }


class ProfilePublicationTest(unittest.TestCase):
    def test_profile_has_all_local_assets_and_canonical_jump_target(self):
        root = Path(__file__).resolve().parents[2]
        content = (root / "README.md").read_text(encoding="utf-8")
        self.assertIn('name="merge-log"', content)
        self.assertIn('href="#user-content-merge-log"', content)
        files = set(re.findall(r'(?:src|srcset)="(\./assets/[^"]+)"', content))
        self.assertIn("./assets/sky-mobile.svg", files)
        self.assertIn("./assets/activity.svg", files)
        for filename in files:
            with self.subTest(filename=filename):
                image = ET.parse(root / filename)
                self.assertEqual(image.getroot().tag, "{http://www.w3.org/2000/svg}svg")

    def test_profile_totals_match_unique_table_links(self):
        root = Path(__file__).resolve().parents[2]
        content = (root / "README.md").read_text(encoding="utf-8")
        section = content.split(START, 1)[1].split(END, 1)[0]
        links = re.findall(
            r'href="https://github\.com/([^/"]+/[^/"]+)/pull/(\d+)"', section
        )
        self.assertTrue(links)
        self.assertEqual(len(links), len(set(links)), "Repeated PR in the table")
        projects = {name for name, _ in links}
        self.assertRegex(
            section.strip(),
            rf"^\*\*{len(links)} merged PRs?\*\* across \*\*{len(projects)} projects?\*\*",
        )

    def test_only_public_external_merges_reach_the_profile(self):
        content = render(
            [
                contribution(1),
                contribution(2, "org/private", "PRIVATE"),
                contribution(3, "org/internal", "INTERNAL"),
                contribution(4, "honorLLQ/own"),
                contribution(5, merged=None),
            ]
        )
        rows = content.split("<tbody>")[1].split("</tbody>")[0]
        self.assertEqual(rows.count("<tr>"), 1)
        self.assertEqual(rows.count("/pull/"), 1)
        self.assertIn(
            'href="https://github.com/org/tool/pull/1">#1</a> Fix issue 1', rows
        )
        self.assertIn("**1 merged PR** across **1 project**", content)
        for number in range(2, 6):
            self.assertNotIn(f"Fix issue {number}", content)
            self.assertNotIn(f"/pull/{number}", content)

    def test_summary_uses_latest_public_merge_even_in_smaller_project(self):
        latest = contribution(7, "embeddings-benchmark/mteb", merged="2026-12-05")
        latest["title"] = "Fix [a](bad)\n& <test> `cache`"
        content = render(
            [
                latest,
                contribution(42),
                contribution(41),
                contribution(43, visibility="PRIVATE", merged="2026-12-06"),
                contribution(44, "Honorllq/tool", merged="2026-12-07"),
                latest,
            ]
        )
        summary = content.split("<table>")[0]
        self.assertIn("**3 merged PRs** across **2 projects**", summary)
        self.assertIn(
            r"[MTEB #7 · Fix \[a\](bad) &amp; &lt;test&gt; \`cache\`]"
            "(https://github.com/embeddings-benchmark/mteb/pull/7)",
            summary,
        )

    def test_latest_merge_uses_beijing_date_across_midnight(self):
        for timestamp, expected in [
            ("2026-12-23T15:59:59Z", "2026-12-23"),
            ("2026-12-23T16:04:59Z", "2026-12-24"),
            ("2026-12-31T16:00:00Z", "2027-01-01"),
        ]:
            with self.subTest(timestamp=timestamp):
                content = render([contribution(4290, merged=timestamp)])
                self.assertIn(f"Latest merge · {expected} (UTC+8) ·", content)

    def test_no_latest_merge_without_eligible_results(self):
        self.assertEqual(render([contribution(1, visibility="PRIVATE")]), render([]))
        self.assertNotIn("Latest", render([]))

    def test_pr_title_cannot_split_the_table_or_end_the_link(self):
        pr = contribution(42)
        pr["title"] = 'Fix "A | B" & <C>\n[link](url) \\'
        row = render([pr]).split("<tbody>")[1]
        self.assertEqual(row.count("<td "), 3)
        self.assertNotIn("<C>", row)
        self.assertIn("Fix &quot;A | B&quot; &amp; &lt;C&gt; [link](url)", row)
        self.assertEqual(row.count('href="https://github.com/org/tool/pull/42"'), 1)

    def test_archive_and_project_details_preserve_every_pull_request(self):
        many = [contribution(n, f"org/project{n}") for n in range(15)]
        content = render(many + [contribution(22, "org/project0")])
        self.assertEqual(content.count("<tbody>"), 2)
        self.assertEqual(content.count("<details>"), 2)
        self.assertIn("3 more projects", content)
        self.assertIn("<strong>2 PRs</strong>", content)
        for pr in many:
            url = f"{pr['repository']['nameWithOwner']}/pull/{pr['number']}"
            self.assertEqual(content.split("<tbody>", 1)[1].count(url + '"'), 1)

    def test_activity_counts_only_visible_unique_prs_and_bounds_the_window(self):
        pr = contribution(1, merged="2026-12-31T17:00:00Z")
        items = [
            pr,
            pr,
            contribution(2, merged="2026-12-31T16:00:00Z"),
            contribution(3, merged="2026-12-04"),
            contribution(4, merged="2026-12-05"),
            contribution(5, visibility="PRIVATE", merged="2027-01-03"),
            contribution(6, "Honorllq/own", merged="2027-01-04"),
        ]
        graphic = activity(group_projects(items))
        ET.fromstring(graphic)
        self.assertIn("3 merges", graphic)
        self.assertIn("2027-01-01 · 2", graphic)
        self.assertIn("2026-12-05 · 1", graphic)
        self.assertNotIn("2026-12-04", graphic)
        self.assertNotIn("2027-01-03", graphic)
        self.assertEqual(graphic, activity(group_projects(items[::-1])))
        ET.fromstring(activity({}))

    def test_refresh_keeps_surrounding_text_and_orders_unique_merges(self):
        older = contribution(10)
        content = render([older, contribution(2, merged="2026-12-02"), older])
        self.assertIn('href="https://github.com/org/tool/pulls?', content)
        self.assertLess(content.index(">#2</a>"), content.index(">#10</a>"))
        self.assertEqual(content.count(">#10</a>"), 1)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "README.md"
            path.write_text(f"Intro\n{START}\nold\n{END}\nBio\n", encoding="utf-8")
            update(path, content)
            update(path, content)
            self.assertEqual(
                path.read_text(encoding="utf-8"),
                f"Intro\n{START}\n{content}\n{END}\nBio\n",
            )

    def test_invalid_markers_leave_the_profile_untouched(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "README.md"
            for original in (START, END + START, START + START + END):
                with self.subTest(original=original):
                    path.write_text(original, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        update(path, "replacement")
                    self.assertEqual(path.read_text(encoding="utf-8"), original)


@patch("update_profile.subprocess.check_output")
class MergedPullRequestsTest(unittest.TestCase):
    def test_overlapping_pages_can_hide_a_missing_pr(self, fetch):
        fetch.return_value = json.dumps(
            [page(4, "A", "B", more=True), page(4, "B", "D")]
        )
        with self.assertRaisesRegex(RuntimeError, "Incomplete GitHub response"):
            merged_prs()

    def test_total_changed_while_paginating(self, fetch):
        fetch.return_value = json.dumps([page(2, "A", more=True), page(3, "B")])
        with self.assertRaisesRegex(RuntimeError, "Incomplete GitHub response"):
            merged_prs()

    def test_complete_pages(self, fetch):
        fetch.return_value = json.dumps([page(2, "A", more=True), page(2, "B")])
        self.assertEqual(merged_prs(), [{"id": "A"}, {"id": "B"}])

    def test_empty_history(self, fetch):
        fetch.return_value = json.dumps([page(0)])
        self.assertEqual(merged_prs(), [])

    def test_incomplete_history(self, fetch):
        for pages in ([], [page(1)], [page(1, "A", more=True)]):
            with self.subTest(pages=pages):
                fetch.return_value = json.dumps(pages)
                with self.assertRaisesRegex(RuntimeError, "Incomplete GitHub response"):
                    merged_prs()
