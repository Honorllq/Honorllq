import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from update_profile import END, START, merged_prs, table, update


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
    def test_only_public_external_merges_reach_the_profile(self):
        content = table(
            [
                contribution(1),
                contribution(2, "org/private", "PRIVATE"),
                contribution(3, "org/internal", "INTERNAL"),
                contribution(4, "honorLLQ/own"),
                contribution(5, merged=None),
            ]
        )
        rows = content[content.index("| Project |") :]
        self.assertEqual(len(rows.splitlines()), 3)
        self.assertEqual(rows.count("/pull/"), 1)
        self.assertIn('[#1](https://github.com/org/tool/pull/1 "Fix issue 1")', content)
        self.assertIn("**1 merged PR** across **1 project**", content)
        for number in range(2, 6):
            self.assertNotIn(f"Fix issue {number}", content)
            self.assertNotIn(f"/pull/{number}", content)

    def test_summary_uses_latest_public_merge_even_in_smaller_project(self):
        latest = contribution(7, "embeddings-benchmark/mteb", merged="2026-12-05")
        latest["title"] = "Fix [a](bad)\n& <test> `cache`"
        content = table(
            [
                latest,
                contribution(42),
                contribution(41),
                contribution(43, visibility="PRIVATE", merged="2026-12-06"),
                contribution(44, "Honorllq/tool", merged="2026-12-07"),
                latest,
            ]
        )
        summary = content.split("| Project |")[0]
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
                content = table([contribution(4290, merged=timestamp)])
                self.assertIn(f"Latest merge · {expected} (UTC+8) ·", content)

    def test_no_latest_merge_without_eligible_results(self):
        self.assertEqual(table([contribution(1, visibility="PRIVATE")]), table([]))
        self.assertNotIn("Latest", table([]))

    def test_pr_title_cannot_split_the_table_or_end_the_link(self):
        pr = contribution(42)
        pr["title"] = 'Fix "A | B" & <C>\n[link](url) \\'
        row = table([pr]).splitlines()[-1]
        self.assertEqual(row.count("|"), 5)
        self.assertIn(
            "[#42](https://github.com/org/tool/pull/42 "
            '"Fix &quot;A &#124; B&quot; &amp; &lt;C&gt; [link](url) &#92;")',
            row,
        )

    def test_refresh_keeps_surrounding_text_and_orders_unique_merges(self):
        older = contribution(10)
        content = table([older, contribution(2, merged="2026-12-02"), older])
        self.assertIn("[2](https://github.com/org/tool/pulls?", content)
        self.assertLess(content.index("[#2]"), content.index("[#10]"))
        self.assertEqual(content.count("[#10]"), 1)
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
