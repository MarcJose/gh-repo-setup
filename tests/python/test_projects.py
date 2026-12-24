# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Tests of GitHub Projects against a project in memory."""

import unittest
from datetime import date

from gh_repo_setup.config import Config, ProjectConfig
from gh_repo_setup.errors import RepoSetupError
from gh_repo_setup.github import ApiError
from gh_repo_setup.items import load_catalog
from gh_repo_setup.projects import Board, this_monday

REPO = {"node_id": "R1", "name": "demo"}


class FakeProjects:
    def __init__(self, exists=False, linked=False, fail_create=False):
        self.exists, self.linked, self.fail_create = exists, linked, fail_create
        self.columns = [{"id": n, "name": n, "color": "PINK", "description": "own"}
                        for n in ("Todo", "In Progress", "Done")]
        self.fields, self.views, self.writes, self.readme = {}, {"View 1": {}}, [], ""
        self.auto_add = False

    def graphql(self, query, v):
        if query.startswith("query"):
            if "repositoryOwner" in query:
                nodes = [{"id": "P1", "title": "demo", "closed": False, "url": "https://x/1"}] if self.exists else []
                nodes.insert(0, {"id": "P0", "title": "demo", "closed": True})
                return {"repositoryOwner": {"id": "O1", "projectsV2": {"nodes": nodes}}}
            if "workflows(" in query:
                return {"node": {"workflows": {"nodes": [{"name": "Item closed", "enabled": True},
                                                         {"name": "Auto-add to project", "enabled": self.auto_add}]}}}
            if "repositories(" in query:
                return {"node": {"repositories": {"nodes": [{"id": "R1"}] if self.linked else [],
                                                  "pageInfo": {"hasNextPage": False, "endCursor": None}}}}
            fields = [{}, {"id": "status", "name": "Status", "options": self.columns}]
            fields += [{"id": name, "name": name} for name in self.fields]
            return {"node": {"fields": {"nodes": fields},
                             "views": {"nodes": [{"id": name, "name": name, "number": i}
                                                 for i, name in enumerate(self.views, 1)]}}}
        self.writes.append(query)
        if "createProjectV2(" in query:
            if self.fail_create:
                raise ApiError("no", 403)
            self.exists = self.linked = True
            return {"createProjectV2": {"projectV2": {"id": "P1", "url": "https://x/1"}}}
        if "updateProjectV2(" in query:
            self.readme = v["readme"]
        elif "linkProjectV2" in query:
            self.linked = True
        elif "updateProjectV2Field" in query:
            self.columns = [{"id": o["name"]} | o for o in v["options"]]
        elif "createProjectV2Field" in query:
            self.fields[v["name"]] = v
        elif "createProjectV2View" in query:
            self.views[v["name"]] = v
            return {"createProjectV2View": {"projectV2View": {"id": v["name"]}}}
        elif "updateProjectV2View" in query:
            del self.views[v["view"]]
            self.views[v["name"]] = v


def board(fake, name="scrum", **options):
    return Board(fake, Config("acme/demo"), ProjectConfig(name, **options), REPO)


def plan(fake, board="scrum", **options):
    return Board(fake, Config("acme/demo"), ProjectConfig(board, **options), REPO).plan()


def apply(items):
    for item in items:
        if item.apply:
            item.apply()


class ProjectTest(unittest.TestCase):
    def test_create_every_board_then_nothing_is_left(self):
        for name, board in load_catalog("boards")["boards"].items():
            with self.subTest(board=name):
                fake = FakeProjects()
                items = plan(fake, name)
                self.assertEqual(fake.writes, [], "planning must not write")
                apply(items)
                self.assertEqual([i.name for i in plan(fake, name) if i.apply], [])
                self.assertEqual(list(fake.views), [v["name"] for v in board["views"]])
                self.assertEqual([c["name"] for c in fake.columns],
                                 ["Backlog", "Ready", "In progress", "In review", "Done"])
                self.assertEqual(fake.columns[-1]["id"], "Done")
                self.assertNotIn("{{", fake.readme)

    def test_existing_project_is_only_completed(self):
        fake = FakeProjects(exists=True)
        apply(plan(fake))
        self.assertTrue(fake.linked)
        self.assertIn("View 1", fake.views)
        self.assertEqual(fake.columns[0], {"id": "Todo", "name": "Todo", "color": "PINK", "description": "own"})
        self.assertIn("Backlog", [c["name"] for c in fake.columns])
        self.assertFalse(any("createProjectV2(" in w for w in fake.writes))

    def test_iterations_in_weeks(self):
        fake = FakeProjects()
        apply(plan(fake, weeks=1, count=2, start=date(2026, 12, 28)))
        self.assertEqual(fake.fields["Sprint"]["iteration"], {
            "startDate": "2026-12-28", "duration": 7, "iterations": [
                {"title": "Sprint 1", "startDate": "2026-12-28", "duration": 7},
                {"title": "Sprint 2", "startDate": "2027-01-04", "duration": 7}]})
        apply(plan(fake := FakeProjects(), weeks=3))
        self.assertIn("**21 days**", fake.readme)

    def test_the_first_sprint_is_the_current_one(self):
        for day in (21, 24, 27):
            self.assertEqual(this_monday(date(2026, 12, day)), date(2026, 12, 21))

    def test_failed_creation_does_not_touch_anything_else(self):
        fake = FakeProjects(fail_create=True)
        for item in plan(fake):
            with self.assertRaises(ApiError):
                item.apply()
        self.assertEqual(len(fake.writes), 1)

    def test_manual_steps(self):
        fake = FakeProjects()
        scrum = board(fake)
        items = scrum.plan()
        self.assertEqual(["link is shown once" in s.url for s in scrum.manual_steps(True)], [True, True])
        apply(items)
        self.assertEqual([s.url for s in scrum.manual_steps(False)],
                         ["https://x/1/workflows", "https://x/1/views/4"])

        fake.auto_add = True
        scrum = board(fake)
        scrum.plan()
        self.assertEqual(scrum.manual_steps(True), [], "the dates matter for a new view only")
        fake.linked = False
        scrum = board(fake)
        scrum.plan()
        self.assertEqual(len(scrum.manual_steps(True)), 1, "the workflow may not cover the new repository")

        kanban = board(FakeProjects(), "kanban")
        kanban.plan()
        self.assertEqual(len(kanban.manual_steps(True)), 1)
        self.assertEqual(kanban.manual_steps(False), [], "nothing to do if the project was not created")

    def test_invalid_configuration(self):
        for options in ({"weeks": 0}, {"weeks": True}, {"start": "2027-01-04"}, {"title": 1}):
            with self.subTest(options=options), self.assertRaises(RepoSetupError):
                ProjectConfig("scrum", **options)
        with self.assertRaises(RepoSetupError):
            plan(FakeProjects(), "unknown")

    def test_boards_use_known_fields(self):
        catalog = load_catalog("boards")
        for board in catalog["boards"].values():
            self.assertLessEqual(set(board["fields"]), catalog["fields"].keys())
            self.assertLessEqual({v["layout"] for v in board["views"]}, {"TABLE", "BOARD", "ROADMAP"})


if __name__ == "__main__":
    unittest.main()
