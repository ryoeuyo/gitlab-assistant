import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from gitlab_assistant.__main__ import run
from gitlab_assistant.normalizer import diff
from gitlab_assistant.provider import collect
from gitlab_assistant.report import render


ISSUE_URL = "https://gitlab.example/team/app/-/issues/3"


def task(**fields):
    return {"task": "team/app#3", "url": ISSUE_URL, "title": "Task", "labels": [], **fields}


class CollectTests(unittest.TestCase):
    @patch("gitlab_assistant.provider.request")
    def test_loads_assigned_issues_and_all_comment_pages(self, request):
        issue = dict(id=45, project_id=9, iid=3, references={"full": "team/app#3"},
                     web_url=ISSUE_URL, title="Task", labels=["b", "a", "b"])
        first_page = [{"system": True}] * 100
        note = dict(id=101, system=False, author={"username": "dev"}, body="Ready")
        request.side_effect = [[issue], first_page, [note]]
        config = SimpleNamespace(gitlab_url="https://gitlab.example",
                                 gitlab_token="test-token", user_id=7)

        self.assertEqual(collect(config), {
            "45": task(labels=["a", "b"], comments={"101": {"author": "dev", "body": "Ready"}}),
        })
        issues_request, first_notes_request, last_notes_request = [
            urlsplit(call.args[0]) for call in request.call_args_list
        ]
        self.assertEqual(issues_request.path, "/api/v4/issues")
        filters = parse_qs(issues_request.query)
        self.assertEqual(filters["assignee_id"], ["7"])
        self.assertEqual(filters["state"], ["opened"])
        self.assertEqual(first_notes_request.path, "/api/v4/projects/9/issues/3/notes")
        self.assertEqual(last_notes_request.path, first_notes_request.path)
        self.assertEqual(parse_qs(last_notes_request.query)["page"], ["2"])


class DiffTests(unittest.TestCase):
    def test_reports_task_and_comment_changes(self):
        before = {
            "1": task(labels=["old"], comments={
                "1": {"author": "dev", "body": "Draft"},
                "2": {"author": "reviewer", "body": "Old note"},
            }),
            "2": task(title="Leaving"),
        }
        after = {
            "1": task(title="Updated", labels=["new"], comments={
                "1": {"author": "dev", "body": "Ready"},
                "3": {"author": "reviewer", "body": "Approved"},
            }),
            "3": task(title="New task"),
        }

        updated, left, appeared = diff(before, after)
        self.assertEqual([updated["kind"], left["kind"], appeared["kind"]],
                         ["updated", "left_scope", "appeared"])
        self.assertEqual(updated["changes"], {
            "title": {"before": "Task", "after": "Updated"},
            "labels": {"added": ["new"], "removed": ["old"]},
            "comments": [
                {"kind": "edited", "author": "dev", "body": "Ready", "url": ISSUE_URL + "#note_1"},
                {"kind": "removed", "author": "reviewer"},
                {"kind": "added", "author": "reviewer", "body": "Approved", "url": ISSUE_URL + "#note_3"},
            ],
        })

    def test_legacy_snapshot_establishes_comment_baseline(self):
        previous = {"1": task(labels=["a", "b"])}
        current = {"1": task(labels=["b", "a"], comments={
            "1": {"author": "dev", "body": "Existing note"},
        })}
        self.assertEqual(diff(previous, current), [])
        self.assertEqual(diff(current, current), [])


class ReportTests(unittest.TestCase):
    @patch("gitlab_assistant.report.request")
    def test_passes_comment_changes_to_model(self, request):
        request.return_value = {"choices": [{"message": {"content": "  Новый комментарий.  "}}]}
        config = SimpleNamespace(llm_url="https://llm.example", llm_key="test-key", model="test-model")
        previous = {"1": task(comments={})}
        current = {"1": task(comments={"1": {"author": "dev", "body": "Ready"}})}
        changes = diff(previous, current)

        self.assertEqual(render(config, changes, initial=False), "Новый комментарий.")
        self.assertEqual(request.call_args.args[0], "https://llm.example/chat/completions")
        payload = request.call_args.args[2]
        self.assertEqual(json.loads(payload["messages"][-1]["content"]), changes)


class SnapshotTests(unittest.TestCase):
    @patch("gitlab_assistant.__main__.deliver")
    @patch("gitlab_assistant.__main__.render", return_value="Report")
    @patch("gitlab_assistant.__main__.collect")
    def test_updates_snapshot_only_after_successful_delivery(self, collect, render, deliver):
        before = {"1": task(comments={})}
        after = {"1": task(comments={"1": {"author": "dev", "body": "Ready"}})}
        collect.side_effect = [before, after, after]

        with TemporaryDirectory() as directory:
            database = Path(directory) / "snapshots.sqlite"
            config = SimpleNamespace(database=database, gitlab_url="https://gitlab.example", user_id=7)
            run(config)
            render.assert_called_once_with(config, diff({}, before), initial=True)

            deliver.side_effect = [RuntimeError("Delivery failed"), None]
            with self.assertLogs(level="ERROR"), self.assertRaisesRegex(RuntimeError, "Delivery failed"):
                run(config)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(json.loads(connection.execute("SELECT issues FROM snapshots").fetchone()[0]),
                                 before)

            run(config)
            render.assert_called_with(config, diff(before, after), initial=False)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(json.loads(connection.execute("SELECT issues FROM snapshots").fetchone()[0]),
                                 after)
