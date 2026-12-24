# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""The desired state: command line options on top of a configuration file."""

import re
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .errors import GithubInitError

DEFAULT_FILE = Path("github-init.toml")
# Branches of each flow; the first one must exist, the others are created from it.
FLOWS = {"github-flow": ("main",), "git-flow": ("main", "develop")}
PROFILES = ("default", "compliance")
VISIBILITIES = ("private", "public", "internal")
PERMISSIONS = ("pull", "triage", "push", "maintain", "admin")
# What the profile decides unless the configuration does.
PROFILE_OPTIONS = {
    "default": {"reviews": 0},
    "compliance": {"reviews": 1},
}


@dataclass(frozen=True)
class ProjectConfig:
    """The [project] table. Without weeks, count and start the values of boards.toml apply."""

    type: str
    title: str | None = None
    weeks: int | None = None
    count: int | None = None
    start: date | None = None

    def __post_init__(self):
        if not isinstance(self.type, str) or not isinstance(self.title, str | None):
            raise GithubInitError("'type' and 'title' of the project must be texts.")
        for name in ("weeks", "count"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or not 1 <= value <= 52):
                raise GithubInitError(f"'{name}' of the project must be a number from 1 to 52.")
        if isinstance(self.start, datetime) or not isinstance(self.start, date | None):
            raise GithubInitError("'start' of the project must be a date without quotes, such as 2027-01-04.")


@dataclass(frozen=True)
class Config:
    repository: str
    host: str = "github.com"
    flow: str = "github-flow"
    profile: str = "default"
    settings: dict = field(default_factory=dict)
    project: ProjectConfig | None = None
    create: str | None = None  # visibility of the repository, if it has to be created
    description: str | None = None
    license: str | None = None
    contact: str | None = None
    releases: bool = True
    reviews: int | None = None
    signed_commits: bool = True
    admin_bypass: bool = False  # admins may merge a pull request against the rules
    checks: list = field(default_factory=list)  # required besides those of the templates
    topics: list = field(default_factory=list)
    retention_days: int | None = None  # of logs and artifacts
    teams: dict = field(default_factory=dict)
    reviewers: list | None = None  # of deployments
    skip: list = field(default_factory=list)

    def __post_init__(self):
        for name in ("repository", "host", "flow", "profile"):
            if not isinstance(getattr(self, name), str):
                raise GithubInitError(f"'{name}' must be a text.")
        for name in ("create", "description", "license", "contact"):
            if not isinstance(getattr(self, name), str | None):
                raise GithubInitError(f"'{name}' must be a text.")
        for name in ("settings", "teams"):
            if not isinstance(getattr(self, name), dict):
                raise GithubInitError(f"'{name}' must be a table: [{name}]")
        for name in ("skip", "reviewers", "checks", "topics"):
            value = getattr(self, name)
            if value is not None and not (isinstance(value, list) and all(isinstance(entry, str) for entry in value)):
                raise GithubInitError(f"'{name}' must be a list of texts.")
        for name in ("releases", "signed_commits", "admin_bypass"):
            if not isinstance(getattr(self, name), bool):
                raise GithubInitError(f"'{name}' must be true or false.")
        days = self.retention_days
        if days is not None and (type(days) is not int or not 1 <= days <= 400):
            raise GithubInitError("'retention_days' must be a number from 1 to 400.")
        for topic in self.topics:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", topic):
                raise GithubInitError(f"Invalid topic '{topic}', expected lower case letters, digits and hyphens.")
        if self.reviews is not None and (type(self.reviews) is not int or not 0 <= self.reviews <= 10):
            raise GithubInitError("'reviews' must be a number from 0 to 10.")
        if self.create is not None and self.create not in VISIBILITIES:
            raise GithubInitError(f"Unknown visibility '{self.create}', expected one of: {', '.join(VISIBILITIES)}.")
        for team, permission in self.teams.items():
            if not re.fullmatch(r"[A-Za-z0-9_-]+", team) or permission not in PERMISSIONS:
                raise GithubInitError(f"Team '{team}' needs one of: {', '.join(PERMISSIONS)}.")
        for name in self.reviewers or []:
            if not re.fullmatch(r"([A-Za-z0-9_-]+/)?[A-Za-z0-9_-]+", name):
                raise GithubInitError(f"Invalid reviewer '{name}', expected USER or ORGANIZATION/TEAM.")
        if self.license is not None and not re.fullmatch(r"[A-Za-z0-9.-]+", self.license):
            raise GithubInitError(f"Invalid license '{self.license}', expected a name such as MIT.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9._-]+", self.repository):
            raise GithubInitError(f"Invalid repository '{self.repository}', expected OWNER/REPO.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", self.host):
            raise GithubInitError(f"Invalid host '{self.host}', expected a name such as github.com.")
        if self.flow not in FLOWS:
            raise GithubInitError(f"Unknown flow '{self.flow}', expected one of: {', '.join(FLOWS)}.")
        if self.profile not in PROFILES:
            raise GithubInitError(f"Unknown profile '{self.profile}', expected one of: {', '.join(PROFILES)}.")

    @property
    def branches(self) -> tuple[str, ...]:
        return FLOWS[self.flow]

    def option(self, name: str):
        """The value of an option, which may come from the profile."""
        value = getattr(self, name)
        return PROFILE_OPTIONS[self.profile][name] if value is None else value


def check_keys(values: dict, cls: type, where: str) -> None:
    unknown = values.keys() - cls.__dataclass_fields__.keys()
    if unknown:
        raise GithubInitError(f"Unknown entries in {where}: {', '.join(sorted(unknown))}")


def load_config(path: Path | None, options: dict) -> Config:
    """Read the file (./github-init.toml if there is one) and apply the given options."""
    if path is None and DEFAULT_FILE.is_file():
        path = DEFAULT_FILE
    values = {}
    if path is not None:
        try:
            values = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise GithubInitError(f"Cannot read {path}: {error}") from error
        check_keys(values, Config, str(path))
    project = values.pop("project", {})
    if not isinstance(project, dict):
        raise GithubInitError("'project' must be a table: [project]")
    check_keys(project, ProjectConfig, "[project]")
    options = {name: value for name, value in options.items() if value is not None}
    for name in ProjectConfig.__dataclass_fields__:
        option = "project" if name == "type" else f"project_{name}"
        if option in options:
            project[name] = options.pop(option)
    # Tables are extended, and everything else is replaced.
    for name in ("settings", "teams"):
        if name in options and isinstance(values.get(name, {}), dict):
            options[name] = values.get(name, {}) | dict(options[name])
    if project:
        if "type" not in project:
            raise GithubInitError("The project needs a type: --project or 'type' in [project].")
        values["project"] = ProjectConfig(**project)
    values.update(options)
    if "repository" not in values:
        raise GithubInitError("No repository given. Pass OWNER/REPO or set 'repository' in github-init.toml.")
    return Config(**values)
