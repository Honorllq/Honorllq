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
        self.assertEqual(len(content.splitlines()), 3)
        self.assertIn('[#1](https://github.com/org/tool/pull/1 "Fix issue 1")', content)
        self.assertNotIn("Fix issue 2", content)
        self.assertEqual(content.count("/pull/"), 1)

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
