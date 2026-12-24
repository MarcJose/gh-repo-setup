# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Creating a repository, and what one looks like before it exists."""

import time

from .config import Config
from .errors import GithubInitError
from .github import ApiError, GitHub


class NewRepository(GitHub):
    """Answers as GitHub would right after creating the repository, for the plan of --dry-run."""

    def __init__(self, github: GitHub, config: Config):
        self.github, self.path = github, f"repos/{config.repository}"
        login = config.repository.split("/")[0]
        self.owner = github.get(f"users/{login}")
        if self.owner is None:
            raise GithubInitError(f"There is no user or organization '{login}' on {config.host}.")
        self.organization = self.owner["type"] == "Organization"
        if self.organization:
            account = github.get(f"orgs/{login}") or {}
        else:
            account = github.request("GET", "user")
            if account["login"].lower() != login.lower():
                raise GithubInitError(f"Only {login} can create this repository, but you are {account['login']}.")
        free = account.get("plan", {}).get("name") == "free"
        self.no_rulesets = free and config.create != "public"
        self.repo = {
            "name": config.repository.split("/")[1], "node_id": "", "owner": self.owner,
            "visibility": config.create, "description": config.description, "permissions": {"admin": True},
            "default_branch": "main", "allow_squash_merge": True, "allow_merge_commit": True,
            "allow_rebase_merge": True, "allow_auto_merge": False, "allow_update_branch": False,
            "delete_branch_on_merge": False, "has_wiki": True, "has_projects": True, "has_issues": True,
            "has_discussions": False, "homepage": None, "is_template": False, "web_commit_signoff_required": False,
        }

    def graphql(self, query: str, variables: dict) -> dict:
        return self.github.graphql(query, variables)

    def request(self, method: str, path: str, body: dict | None = None):
        if method != "GET":
            raise AssertionError("a plan must not write")
        if path == self.path:
            return self.repo
        if not path.startswith(f"{self.path}/"):
            return self.github.request(method, path)
        rest = path.removeprefix(f"{self.path}/")
        if rest == "git/ref/heads/main":
            return {"object": {"sha": ""}}
        if rest.startswith("rulesets") and self.no_rulesets:
            raise ApiError("not part of the plan", 403)
        if rest.startswith(("rulesets", "labels", "teams", "rules/")):
            return []
        raise ApiError(f"{path}: does not exist yet", 404)


def create(github: GitHub, preview: NewRepository, config: Config) -> dict:
    """Create the repository with a branch main, and return it."""
    login, name = config.repository.split("/")
    body = {"name": name, "description": config.description or "", "private": config.create != "public",
            "auto_init": True}
    if preview.organization:
        github.request("POST", f"orgs/{login}/repos", body | {"visibility": config.create})
    else:
        github.request("POST", "user/repos", body)
    path = f"repos/{config.repository}"
    for _ in range(10):
        repo = github.get(path)
        branch = repo and repo["default_branch"]
        if branch and github.get(f"{path}/git/ref/heads/{branch}", missing=(404, 409)):
            if branch != "main":
                github.request("POST", f"{path}/branches/{branch}/rename", {"new_name": "main"})
                repo["default_branch"] = "main"
            return repo
        time.sleep(1)
    raise GithubInitError(f"{config.repository} was created, but is not ready yet. Run github-init again later.")
