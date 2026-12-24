# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""What a plan consists of, and helpers to compare values."""

import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources

from .config import Config
from .github import GitHub


@dataclass(frozen=True)
class Item:
    """One line of the result. `apply` is None if nothing has to change."""

    name: str
    detail: str = ""
    apply: Callable[[], None] | None = None
    # For something that gh-repo-setup cannot change now; `detail` says why.
    blocked: bool = False


@dataclass(frozen=True)
class ManualStep:
    """Something left to do by hand: what it is, where to go and what to click."""

    title: str
    url: str
    clicks: tuple[str, ...]


@dataclass(frozen=True)
class Target:
    """The repository to set up. `created` if gh-repo-setup has just created it."""

    github: GitHub
    config: Config
    repo: dict
    created: bool = False

    @property
    def path(self) -> str:
        return f"repos/{self.config.repository}"

    @property
    def public(self) -> bool:
        return self.repo["visibility"] == "public"

    @property
    def in_organization(self) -> bool:
        return self.repo["owner"]["type"] == "Organization"


def load_catalog(name: str) -> dict:
    return tomllib.loads(resources.files(__package__).joinpath(f"{name}.toml").read_text(encoding="utf-8"))


def show(value) -> str:
    if value is None:
        return "not available"
    return str(value).lower() if isinstance(value, bool) else str(value)


def differences(wanted: dict, actual: dict) -> str:
    """The fields that differ, looking into nested tables."""
    found = []
    for field, value in wanted.items():
        current = actual.get(field)
        if isinstance(value, dict):
            found.append(differences({f"{field}.{name}": entry for name, entry in value.items()},
                                     {f"{field}.{name}": entry for name, entry in (current or {}).items()}))
        elif current != value:
            found.append(f"{field}: {show(current)} -> {show(value)}")
    return ", ".join(filter(None, found))
