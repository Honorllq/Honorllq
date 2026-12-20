import json
import unittest
from unittest.mock import patch

from update_profile import merged_prs


def page(total, *ids, more=False):
    connection = {
        "totalCount": total,
        "pageInfo": {"hasNextPage": more},
        "nodes": [{"id": node_id} for node_id in ids],
    }
    return {"data": {"user": {"pullRequests": connection}}}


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
