# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Tests without network access: tests/check.py --tests"""

import base64
import contextlib
import io
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gh_repo_setup import cli, config
from gh_repo_setup.config import Config, ProjectConfig, load_config
from gh_repo_setup.errors import RepoSetupError
from gh_repo_setup.files import BRANCH, render, templates
from gh_repo_setup.github import ApiError, GitHub
from gh_repo_setup.items import load_catalog
from gh_repo_setup.plan import select_settings


class FakeGitHub(GitHub):
    """A repository in memory. Fields in `ignored` are dropped silently, as GitHub does."""

    def __init__(self, branches=("main",), rulesets=True, ignored=(), fail=None, exists=True, tree=(), **fields):
        self.exists, self.offers_rulesets, self.ignored, self.fail = exists, rulesets, ignored, fail
        self.trees = {branch: dict.fromkeys(tree, "") for branch in branches}
        self.rulesets, self.features, self.labels, self.teams = {}, {}, [], {}
        self.environment, self.policies, self.pulls, self.writes = None, [], [], []
        self.repo = {
            "name": "demo", "node_id": "R1", "visibility": "public", "description": None,
            "owner": {"type": "Organization", "login": "acme"}, "permissions": {"admin": True},
            "default_branch": "main", "allow_merge_commit": True, "allow_squash_merge": True,
            "allow_rebase_merge": True, "delete_branch_on_merge": False,
        } | fields

    def graphql(self, query, variables):
        change = variables["input"]
        branch = change["branch"]["branchName"]
        self.writes.append(("COMMIT", branch, change))
        for file in change["fileChanges"]["additions"]:
            self.trees[branch][file["path"]] = base64.b64decode(file["contents"]).decode()
        return {}

    def request(self, method, path, body=None):
        if method != "GET":
            self.writes.append((method, path, body))
            if self.fail and self.fail in f"{path} {body}":
                raise ApiError("HTTP 422", 422)
        path, _, query = path.partition("?")
        known = {
            "user": {"login": "me", "id": 7, "name": "Me", "plan": {"name": "free"}},
            "users/acme": {"type": self.repo["owner"]["type"], "login": "acme", "id": 1, "name": "Acme Inc."},
            "users/me": {"type": "User", "login": "me", "id": 7},
            "orgs/acme": {"plan": {"name": "team"}},
            "orgs/acme/teams/devs": {"id": 5},
            "licenses/mit": {"body": "MIT (c) [year] [fullname]"},
        }
        if path in known:
            return known[path]
        if path == "orgs/acme/repos":
            self.exists = True
            self.repo |= {"visibility": body["visibility"], "default_branch": "master"}
            self.trees = {"master": {"README.md": "# demo"}}
            return self.repo
        if path.startswith("orgs/acme/teams/devs/"):
            self.teams["devs"] = body["permission"]
            return None
        if not path.startswith("repos/acme/demo") or not self.exists:
            raise ApiError("HTTP 404", 404)
        return self.inside(method, path.removeprefix("repos/acme/demo").strip("/"), query, body)

    def inside(self, method, path, query, body):
        """What is below repos/acme/demo."""
        kind, _, rest = path.partition("/")
        if not path:
            if method == "PATCH":
                self.repo |= {k: v for k, v in body.items() if k not in self.ignored}
        elif path == "branches/master/rename":
            self.trees["main"] = self.trees.pop("master")
        elif path == "git/refs":
            self.trees[body["ref"].removeprefix("refs/heads/")] = dict(self.trees["main"])
        elif path.startswith("git/refs/heads/"):
            del self.trees[path.removeprefix("git/refs/heads/")]
        elif path.startswith("git/ref/heads/"):
            if path.removeprefix("git/ref/heads/") in self.trees:
                return {"object": {"sha": "abc"}}
            raise ApiError("HTTP 404", 404)
        elif path.startswith("git/trees/"):
            branch = rest.removeprefix("trees/")
            if branch not in self.trees:
                raise ApiError("HTTP 404", 404)
            return {"tree": [{"path": name} for name in self.trees[branch]]}
        elif kind == "contents":
            text = self.trees.get(query.removeprefix("ref="), {}).get(rest)
            if text is None:
                raise ApiError("HTTP 404", 404)
            return {"content": base64.b64encode(text.encode()).decode()}
        elif kind == "pulls":
            if method == "POST":
                self.pulls.append({"html_url": "https://x/pull/1"})
                return self.pulls[0]
            return self.pulls
        elif kind == "rules":
            return self.active_rules(rest.removeprefix("branches/"))
        elif kind == "rulesets":
            return self.ruleset(method, rest, body)
        elif kind == "labels":
            if method == "POST":
                self.labels.append(body)
            return self.labels
        elif kind == "teams":
            return [{"slug": slug, "permission": permission} for slug, permission in self.teams.items()]
        elif kind == "environments":
            return self.release_environment(method, path, body)
        elif method == "GET":
            if path not in self.features:
                raise ApiError("HTTP 404", 404)
            return self.features[path]
        else:
            self.features[path] = {"enabled": True} | (body or {})
        return self.repo

    def active_rules(self, branch):
        return [rule for ruleset in self.rulesets.values() for rule in ruleset["rules"]
                if f"refs/heads/{branch}" in ruleset["conditions"]["ref_name"]["include"]]

    def ruleset(self, method, number, body):
        if not self.offers_rulesets:
            raise ApiError("HTTP 403", 403)
        if method == "GET":
            return self.rulesets[int(number)] if number else list(self.rulesets.values())
        number = int(number or len(self.rulesets) + 1)
        self.rulesets[number] = json.loads(json.dumps(body)) | {"id": number}
        return self.rulesets[number]

    def release_environment(self, method, path, body):
        if path.endswith("policies"):
            if method == "POST":
                self.policies.append(body)
            return {"branch_policies": self.policies}
        if method == "PUT" and self.repo["visibility"] != "public" and body.keys() != {"deployment_branch_policy"}:
            raise ApiError("HTTP 422", 422)
        if method == "PUT":
            approval = {"type": "required_reviewers", "reviewers": [
                {"type": one["type"], "reviewer": {"id": one["id"]}} for one in body.get("reviewers", [])]}
            self.environment = {"protection_rules": [approval] if approval["reviewers"] else [],
                                "deployment_branch_policy": body["deployment_branch_policy"]}
        if self.environment is None:
            raise ApiError("HTTP 404", 404)
        return self.environment


def run_cli(fake, *args):
    out = io.StringIO()
    # The configuration of this repository itself must not count.
    with mock.patch.object(cli, "GitHub", lambda host: fake), \
            mock.patch.object(config, "DEFAULT_FILE", Path("does-not-exist.toml")), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = cli.main(["acme/demo", *args])
    return code, out.getvalue()


class CliTest(unittest.TestCase):
    def test_setup_then_check_is_clean(self):
        for flow in ("github-flow", "git-flow"):
            for profile in ("default", "compliance"):
                with self.subTest(flow=flow, profile=profile):
                    fake = FakeGitHub()
                    options = ("--flow", flow, "--profile", profile)
                    self.assertEqual(run_cli(fake, *options)[0], 0)
                    self.assertEqual(run_cli(fake, *options, "--check")[0], 0)
                    fake.writes.clear()
                    run_cli(fake, *options)
                    self.assertEqual(fake.writes, [], "a second run must not write")
                    self.assertEqual("develop" in fake.trees, flow == "git-flow")
                    self.assertIs(fake.repo["allow_merge_commit"], True)

    def test_check_and_dry_run_write_nothing(self):
        for option, expected in (("--check", 3), ("--dry-run", 0)):
            fake = FakeGitHub()
            self.assertEqual(run_cli(fake, "--flow", "git-flow", option)[0], expected)
            self.assertEqual(fake.writes, [])

    def test_check_covers_every_field_that_is_set(self):
        fake = FakeGitHub()
        run_cli(fake, "--profile", "compliance")
        for field in {f for _, path, body in fake.writes if path == "repos/acme/demo" for f in body}:
            with self.subTest(field=field):
                good, fake.repo = fake.repo, fake.repo | {field: None}
                self.assertEqual(run_cli(fake, "--profile", "compliance", "--check")[0], 3)
                fake.repo = good

    def test_develop_is_not_deleted_after_merge(self):
        for problem, code in (({}, 0), ({"rulesets": False}, 0), ({"fail": "rulesets"}, 2)):
            fake = FakeGitHub(**problem)
            self.assertEqual(run_cli(fake, "--flow", "git-flow")[0], code)
            self.assertEqual(fake.repo["delete_branch_on_merge"], not problem)

    def test_failures_are_reported_and_the_rest_continues(self):
        for problem in ({"fail": "allow_rebase_merge"}, {"ignored": ("allow_rebase_merge",)}):
            fake = FakeGitHub(**problem)
            code, out = run_cli(fake)
            self.assertEqual(code, 2)
            self.assertRegex(out, "failed +Rebase merging")
            self.assertTrue(fake.repo["delete_branch_on_merge"])

    def test_errors(self):
        self.assertEqual(run_cli(FakeGitHub(branches=()))[0], 1)
        self.assertEqual(run_cli(FakeGitHub(permissions={"admin": False}))[0], 1)


class RepositoryTest(unittest.TestCase):
    def test_new_repository(self):
        options = ("--create", "private", "--flow", "git-flow", "--license", "mit")
        fake = FakeGitHub(exists=False)
        self.assertEqual(run_cli(fake)[0], 1)
        self.assertEqual(run_cli(fake, *options, "--dry-run")[0], 0)
        self.assertEqual(fake.writes, [])
        code, out = run_cli(fake, *options)
        self.assertEqual(code, 0, out)
        self.assertEqual(set(fake.trees), {"main", "develop"})
        self.assertEqual(fake.trees["main"], fake.trees["develop"])
        self.assertIn("Acme Inc.", fake.trees["main"]["LICENSE"])
        self.assertIn("Git flow", fake.trees["main"]["CONTRIBUTING.md"])
        commit = next(body for method, _, body in fake.writes if method == "COMMIT")
        self.assertEqual(commit["message"]["body"], "Signed-off-by: Me <7+me@users.noreply.github.com>")
        checks = next(rule for rule in fake.active_rules("develop") if rule["type"] == "required_status_checks")
        self.assertEqual({check["context"] for check in checks["parameters"]["required_status_checks"]},
                         {"pr-lint", "actionlint", "zizmor", "dependency-review"})
        self.assertEqual(run_cli(fake, *options, "--check")[0], 0)

    def test_mistakes_show_before_the_repository_exists(self):
        for options in (("--license", "none-such"), ("--skip", "none-such")):
            fake = FakeGitHub(exists=False)
            self.assertEqual(run_cli(fake, "--create", "private", *options)[0], 1)
            self.assertEqual(fake.writes, [])

    def test_what_the_api_does_not_offer_is_named_until_it_is_skipped(self):
        link = "https://github.com/acme/demo/settings/security_analysis"
        self.assertIn(link, run_cli(FakeGitHub())[1])
        for skip in ("Dependabot malware alerts", "security"):
            self.assertNotIn(link, run_cli(FakeGitHub(), "--skip", skip)[1])

    def test_files_come_through_a_pull_request(self):
        fake = FakeGitHub(tree=("docs/Contributing.rst", ".github/ISSUE_TEMPLATE/own.md", "renovate.json", "LICENSE"))
        code, out = run_cli(fake, "--license", "mit")
        self.assertEqual(code, 0, out)
        self.assertIn("https://x/pull/1", out)
        self.assertEqual(len(fake.trees["main"]), 4, "main has to stay as it is")
        added = fake.trees[BRANCH]
        self.assertIn("SECURITY.md", added)
        for path in ("CONTRIBUTING.md", ".github/ISSUE_TEMPLATE/bug.yml", ".github/dependabot.yml"):
            self.assertNotIn(path, added)
        self.assertEqual(added["LICENSE"], "")
        # The checks would block every other pull request until the workflows are there.
        self.assertNotIn("required_status_checks", [rule["type"] for rule in fake.active_rules("main")])
        self.assertRegex(run_cli(fake)[1], "open +Files: wait in the pull request")

        fake.trees["main"], fake.pulls = added, []
        run_cli(fake)
        self.assertIn("required_status_checks", [rule["type"] for rule in fake.active_rules("main")])

    def test_a_change_of_the_flow(self):
        fake = FakeGitHub(exists=False)
        run_cli(fake, "--create", "public")
        self.assertRegex(run_cli(fake, "--check")[1], "ok +Files")
        main = fake.trees["main"]
        main["CONTRIBUTING.md"] += "Our own addition.\n"
        out = run_cli(fake, "--flow", "git-flow")[1]
        # What nobody changed is replaced, and the rest only named.
        self.assertIn("target-branch: develop", fake.trees[BRANCH][".github/dependabot.yml"])
        self.assertNotIn("Adapt .github/dependabot.yml", out)
        self.assertIn("Our own addition.", fake.trees[BRANCH]["CONTRIBUTING.md"])
        self.assertIn("Adapt CONTRIBUTING.md", out)
        self.assertIn("Remove: This repository uses GitHub flow.", out)

        fake.trees["develop"], fake.pulls = fake.trees.pop(BRANCH), []
        fake.trees["develop"]["CONTRIBUTING.md"] = "Our own rules."
        code, out = run_cli(fake, "--flow", "git-flow", "--check")
        self.assertEqual((code, "Adapt" in out), (0, False), out)

    def test_a_failed_commit_leaves_no_branch(self):
        fake = FakeGitHub()
        with mock.patch.object(fake, "graphql", side_effect=ApiError("HTTP 403", 403)):
            self.assertEqual(run_cli(fake)[0], 2)
        self.assertEqual(set(fake.trees), {"main"})

    def test_rulesets_only_get_stricter(self):
        fake = FakeGitHub()
        run_cli(fake)
        ruleset = fake.rulesets[1]
        rules = {rule["type"]: rule for rule in ruleset["rules"]}
        rules["pull_request"]["parameters"] |= {"required_approving_review_count": 2,
                                                "required_review_thread_resolution": False}
        ruleset |= {"enforcement": "disabled", "bypass_actors": [{"actor_id": 5}],
                    "rules": [rules["pull_request"], {"type": "required_signatures"}],
                    "conditions": {"ref_name": {"include": ["refs/heads/x"], "exclude": ["refs/heads/main"]}}}
        code, out = run_cli(fake, "--check")
        self.assertEqual(code, 3)
        self.assertIn("required_review_thread_resolution: false -> true", out)
        self.assertEqual(run_cli(fake)[0], 0)
        after = fake.rulesets[1]
        rules = {rule["type"]: rule.get("parameters") for rule in after["rules"]}
        self.assertEqual(rules["pull_request"]["required_approving_review_count"], 2)
        self.assertIs(rules["pull_request"]["required_review_thread_resolution"], True)
        self.assertLessEqual({"required_signatures", "deletion", "non_fast_forward"}, rules.keys())
        self.assertEqual((after["enforcement"], after["bypass_actors"]), ("active", [{"actor_id": 5}]))
        self.assertEqual(after["conditions"]["ref_name"],
                         {"include": ["refs/heads/x", "refs/heads/main"], "exclude": []})

    def test_what_github_does_not_offer_is_named(self):
        code, out = run_cli(FakeGitHub(rulesets=False), "--check")
        self.assertRegex(out, "open +Rulesets: .*paid plan")
        self.assertIn("1 open", out)

    def test_allowed_actions_stay(self):
        fake = FakeGitHub()
        address = "actions/permissions/selected-actions"
        fake.features[address] = {"github_owned_allowed": True, "verified_allowed": False, "patterns_allowed": ["a/*"]}
        run_cli(fake)
        self.assertIs(fake.features[address]["verified_allowed"], True)
        self.assertEqual(fake.features[address]["patterns_allowed"], ["a/*"])

    def test_teams_and_reviewers(self):
        fake = FakeGitHub()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "c.toml")
            path.write_text('reviewers = ["me", "acme/devs"]\n[teams]\ndevs = "push"', encoding="utf-8")
            self.assertEqual(run_cli(fake, "--config", str(path))[0], 0)
            self.assertEqual(fake.teams, {"devs": "push"})
            reviewers = fake.environment["protection_rules"][0]["reviewers"]
            self.assertEqual([one["reviewer"]["id"] for one in reviewers], [7, 5])
            self.assertEqual(fake.policies, [{"name": "v*", "type": "tag"}])
            self.assertEqual(run_cli(fake, "--config", str(path), "--check", "--skip", "files")[0], 0)
            path.write_text('[teams]\nnobody = "push"', encoding="utf-8")
            self.assertEqual(run_cli(fake, "--config", str(path))[0], 1)

    def configured(self, fake, text, *options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "c.toml")
            path.write_text(text, encoding="utf-8")
            return run_cli(fake, "--config", str(path), *options)

    def test_defaults_that_differ_from_github(self):
        fake = FakeGitHub(has_discussions=True, topics=["a"])
        out = run_cli(fake)[1]
        self.assertIn("unsigned commits cannot be merged", out)
        self.assertEqual([fake.repo[name] for name in ("has_wiki", "has_projects", "has_discussions",
                                                       "web_commit_signoff_required")], [False, False, True, True])
        self.assertIn("required_signatures", [rule["type"] for rule in fake.active_rules("main")])
        methods = [rule["parameters"].get("allowed_merge_methods") for rule in fake.active_rules("main")
                   if rule["type"] == "pull_request"]
        self.assertIn(["merge"], methods)
        self.assertEqual(fake.features["actions/permissions/fork-pr-contributor-approval"]["approval_policy"],
                         "all_external_contributors")
        self.assertNotIn("actions/permissions/artifact-and-log-retention", fake.features)
        self.assertEqual(fake.repo["topics"], ["a"])
        self.assertTrue(all("bypass_actors" not in ruleset for ruleset in fake.rulesets.values()))

    def test_options_of_the_configuration(self):
        text = """topics = ["a", "b"]
retention_days = 7
admin_bypass = true
signed_commits = false
checks = ["CodeQL"]
[settings]
allow_merge_commit = false
"""
        fake = FakeGitHub(topics=["a", "c"])
        self.assertEqual(self.configured(fake, text)[0], 0)
        self.assertEqual(fake.features["topics"]["names"], ["a", "c", "b"])
        self.assertEqual(fake.features["actions/permissions/artifact-and-log-retention"]["days"], 7)
        rulesets = {ruleset["name"]: ruleset for ruleset in fake.rulesets.values()}
        self.assertEqual(set(rulesets), {"protect-main", "protect-release-tags"})
        self.assertEqual(rulesets["protect-main"]["bypass_actors"][0]["bypass_mode"], "pull_request")
        self.assertNotIn("bypass_actors", rulesets["protect-release-tags"])
        rules = {rule["type"]: rule.get("parameters") for rule in rulesets["protect-main"]["rules"]}
        self.assertNotIn("required_signatures", rules)
        self.assertEqual(rules["required_status_checks"]["required_status_checks"], [{"context": "CodeQL"}])
        self.assertIn("require build", run_cli(fake, "--require-check", "build", "--dry-run")[1])
        fake.repo["topics"] = fake.features["topics"]["names"]
        self.assertEqual(self.configured(fake, text, "--check")[0], 0)

    def test_the_projects_tab_belongs_to_a_project(self):
        catalog = load_catalog("settings")
        for project in (None, ProjectConfig("kanban")):
            selected = select_settings(catalog, Config("a/b", project=project), "private", "User")
            self.assertEqual([values for name, values in selected if name == "Projects tab"],
                             [{"has_projects": bool(project)}])

    def test_skip(self):
        fake = FakeGitHub()
        run_cli(fake, "--skip", "files", "--skip", "security", "--skip", "Label bug", "--skip", "Merge commits")
        self.assertEqual((fake.features, fake.pulls), ({}, []))
        self.assertNotIn("bug", [label["name"] for label in fake.labels])
        self.assertIn("security", [label["name"] for label in fake.labels])


class TemplateTest(unittest.TestCase):
    VALUES = dict.fromkeys(("REPO", "OWNER", "HOST", "DESCRIPTION", "SECURITY_CONTACT", "CONDUCT_CONTACT"), "x")

    def test_every_template_is_complete(self):
        for flags in ({"GITHUB_FLOW", "PUBLIC", "RELEASES"},
                      {"GIT_FLOW", "PRIVATE", "NO_RELEASES", "SIGNED", "MERGE_COMMITS"}):
            for path, text in templates().items():
                with self.subTest(path=path):
                    result = render(text, flags, self.VALUES, ["npm", "pip"])
                    self.assertNotRegex(result, r"#@|(?<!\$)\{\{")
                    self.assertTrue("\n\n\n" not in result or "\n\n\n" in text)

    def test_repeats_and_conditions(self):
        text = "#@each ECOSYSTEM\n{{ECOSYSTEM}}\n#@if A\na\n#@end\n#@end\n#@if B\nb\n#@end\n"
        self.assertEqual(render(text, {"A"}, {}, ["x", "y"]), "x\na\ny\na\n")
        for wrong in ("#@if A\n", "#@end\n", "#@what A\n#@end\n"):
            with self.assertRaises(ValueError):
                render(wrong, set(), {})

    def test_catalog_names_only_existing_files_and_jobs(self):
        texts = templates()
        for path, rule in load_catalog("templates")["files"].items():
            self.assertTrue(path in texts or path == "LICENSE", path)
            for check in rule.get("checks", []):
                self.assertRegex(texts[path], rf"(?m)^  {re.escape(check)}:")

    @unittest.skipUnless(Path(".github/workflows").is_dir(), "only in a checkout")
    def test_actions_have_the_pins_of_our_own_workflows(self):
        uses = r"uses: (\S+)@(\S+)"
        own = dict(re.findall(uses, "".join(
            path.read_text(encoding="utf-8") for path in Path(".github/workflows").iterdir())))
        for path, text in templates().items():
            for action, commit in re.findall(uses, text):
                with self.subTest(path=path, action=action):
                    self.assertEqual(own.get(action, commit), commit)


class ConfigTest(unittest.TestCase):
    def load(self, text, **options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "c.toml")
            path.write_text(text, encoding="utf-8")
            return load_config(path, options)

    def test_options_win_over_file(self):
        config = self.load('repository = "a/b"\nflow = "git-flow"\nprofile = "compliance"', profile="default")
        self.assertEqual((config.flow, config.profile), ("git-flow", "default"))

    def test_every_entry_has_an_option(self):
        options = {action.dest for action in cli.build_parser()._actions}
        entries = set(Config.__dataclass_fields__) | {f"project_{name}" for name in ProjectConfig.__dataclass_fields__}
        self.assertEqual(entries - options, {"project_type"}, "that one is --project")

    def test_options_give_the_same_as_the_file(self):
        text = """repository = "a/b"
topics = ["x", "y"]
checks = ["CodeQL"]
reviewers = ["a/b"]
signed_commits = false
releases = false
retention_days = 7
settings = { has_wiki = true, homepage = "https://x" }
teams = { devs = "push" }
project = { type = "scrum", weeks = 1, count = 3, start = 2027-01-04 }
"""
        given = """a/b --topic x --topic y --require-check CodeQL --reviewer a/b --no-signed-commits --no-releases
            --retention-days 7 --set has_wiki=true --set homepage=https://x --team devs=push
            --project scrum --project-weeks 1 --project-count 3 --project-start 2027-01-04"""
        options = vars(cli.build_parser().parse_args(given.split()))
        for name in ("config", "check", "dry_run"):
            del options[name]
        self.assertEqual(self.load("", **options), self.load(text))
        merged = self.load(text, settings=[("has_wiki", False)], topics=["z"])
        self.assertEqual(merged.settings, {"has_wiki": False, "homepage": "https://x"})
        self.assertEqual(merged.topics, ["z"])

    def test_invalid_values(self):
        for text in ("", 'repository = "x"', 'repository = "a/b"\nflow = "x"', 'repository = "a/b"\ntypo = 1',
                     'repository = 1', 'repository = "a/b"\nsettings = 1', "not toml",
                     'repository = "a/b"\nreviews = true', 'repository = "a/b"\nskip = "files"',
                     'repository = "a/b"\ntopics = ["A b"]',
                     'repository = "a/b"\nretention_days = 0', 'repository = "a/b"\nsigned_commits = 1',
                     'repository = "a/b"\ncreate = "x"', 'repository = "a/b"\nreviewers = ["a/b/c"]',
                     'repository = "a/b"\n[teams]\nx = "owner"'):
            with self.subTest(text=text), self.assertRaises(RepoSetupError):
                self.load(text)

    def test_project(self):
        self.assertIsNone(self.load('repository = "a/b"').project)
        config = self.load('repository = "a/b"\n[project]\ntype = "scrum"\nweeks = 3', project="kanban")
        self.assertEqual((config.project.type, config.project.weeks), ("kanban", 3))
        for text in ("project = 1", "[project]\nweeks = 1", '[project]\ntype = "scrum"\ntypo = 1'):
            with self.subTest(text=text), self.assertRaises(RepoSetupError):
                self.load('repository = "a/b"\n' + text)

    def test_own_settings(self):
        def fields(**settings):
            selected = select_settings(load_catalog("settings"), Config("a/b", settings=settings), "private", "User")
            return {k: v for _, values in selected for k, v in values.items()}

        self.assertNotIn("has_discussions", fields())
        self.assertIs(fields(has_discussions=True)["has_discussions"], True)
        self.assertIs(fields()["has_wiki"], False)
        self.assertIs(fields(has_wiki=True)["has_wiki"], True)
        self.assertIs(fields(allow_auto_merge=True)["allow_auto_merge"], True)
        self.assertIs(fields(delete_branch_on_merge=False)["delete_branch_on_merge"], False)
        policy = "pull_request_creation_policy"  # only in the other profile
        self.assertNotIn(policy, fields())
        self.assertEqual(fields(**{policy: "all"})[policy], "all")
        with self.assertRaises(RepoSetupError):
            fields(visibility="public")


class CatalogTest(unittest.TestCase):
    def test_no_unknown_keys(self):
        allowed = {"name", "set", "github-flow", "git-flow", "profile", "visibility", "owner", "project"}
        for setting in load_catalog("settings")["setting"]:
            self.assertLessEqual(setting.keys(), allowed)


class GitHubTest(unittest.TestCase):
    def test_status_of_errors(self):
        with mock.patch("shutil.which", return_value="gh"):
            github = GitHub("github.example")
        failed = subprocess.CompletedProcess([], 1, "HTTP/2.0 404 Not Found\nA: b\n\n{}", "gh: no status here")
        done = subprocess.CompletedProcess([], 0, 'HTTP/2.0 200 OK\nA: b\n\n{"a":\n\n1}', "")
        empty = subprocess.CompletedProcess([], 0, "HTTP/2.0 204 No Content\nA: b\n\n", "")
        for answer, expected in ((done, {"a": 1}), (empty, None)):
            with mock.patch("subprocess.run", return_value=answer):
                self.assertEqual(github.request("GET", "repos/a/b"), expected)
        with mock.patch("subprocess.run", return_value=failed):
            self.assertIsNone(github.get("repos/a/b"))
            with self.assertRaises(ApiError) as caught:
                github.request("PATCH", "repos/a/b", {})
        self.assertEqual(caught.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
