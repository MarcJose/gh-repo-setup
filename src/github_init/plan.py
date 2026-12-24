# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Compares the desired state with a repository and applies the differences."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from .access import plan_environments, plan_labels, plan_teams, plan_topics
from .config import Config
from .errors import GithubInitError
from .features import manual_features, plan_features
from .files import Files, templates
from .github import ApiError, GitHub
from .items import Item, ManualStep, Target, differences, load_catalog
from .new import NewRepository, create
from .projects import Board
from .rulesets import plan_rulesets, read_rulesets, required_checks, will_protect

AREAS = ("files", "branches", "rulesets", "settings", "security", "labels", "teams", "environments")


@dataclass(frozen=True)
class Plan:
    items: list[Item]
    # Called after the items; True if they were only shown and not applied.
    manual_steps: Callable[[bool], list[ManualStep]] = lambda planned: []


def select_settings(catalog: dict, config: Config, visibility: str, owner: str) -> list[tuple[str, dict]]:
    """The settings that apply to this repository, with the user's own values."""
    known = set(catalog["optional"])
    selected = []
    for setting in catalog["setting"]:
        for key in ("set", "github-flow", "git-flow"):
            known.update(setting.get(key, {}))
        fields = setting.get("set", {}) | setting.get(config.flow, {})
        overridden = bool(fields.keys() & config.settings.keys())
        if setting.get("profile", config.profile) != config.profile and not overridden:
            continue
        if visibility not in setting.get("visibility", [visibility]) or setting.get("owner", owner) != owner:
            continue
        if setting.get("project", bool(config.project)) != bool(config.project):
            continue
        if fields:
            selected.append((setting["name"], {k: config.settings.get(k, v) for k, v in fields.items()}))

    unknown = config.settings.keys() - known
    if unknown:
        raise GithubInitError(f"Unknown settings: {', '.join(sorted(unknown))}")
    selected += [(name, {name: config.settings[name]}) for name in catalog["optional"] if name in config.settings]
    return selected


def develop_is_protected(github: GitHub, repo_path: str) -> bool:
    # 403: rulesets are not part of the plan.
    rules = github.get(f"{repo_path}/rules/branches/develop?per_page=100", missing=(403, 404)) or []
    return any(rule["type"] == "deletion" for rule in rules)


def plan_branches(target: Target) -> list[Item]:
    github = target.github

    def sha(branch: str) -> str | None:
        ref = github.get(f"{target.path}/git/ref/heads/{branch}", missing=(404, 409))  # 409: empty repository
        return ref and ref["object"]["sha"]

    base, *others = target.config.branches
    if sha(base) is None:
        raise GithubInitError(f"{target.config.repository} has no branch '{base}'. Create it first.")
    items = [Item(f"Branch {base}")]
    for branch in others:
        def apply(branch=branch):
            # Read again: the files may have come in between.
            github.request("POST", f"{target.path}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha(base)})

        missing = sha(branch) is None
        items.append(Item(f"Branch {branch}", f"create from {base}" if missing else "", apply if missing else None))
    return items


def plan_settings(target: Target, will_be_protected: bool) -> list[Item]:
    github, config, repo = target.github, target.config, target.repo
    settings = select_settings(load_catalog("settings"), config, repo["visibility"], repo["owner"]["type"])
    items = []
    for name, wanted in settings:
        note = ""
        deletes_develop = bool(wanted.get("delete_branch_on_merge")) and "develop" in config.branches
        if deletes_develop and not will_be_protected and not develop_is_protected(github, target.path):
            note, deletes_develop = "stays off, as no ruleset protects develop", False
            wanted = wanted | {"delete_branch_on_merge": False}

        def apply(wanted=wanted, deletes_develop=deletes_develop):
            if deletes_develop and not develop_is_protected(github, target.path):
                raise ApiError("not changed, as no ruleset protects develop", None)
            # GitHub silently ignores fields it does not support, so look at the answer.
            rest = differences(wanted, github.request("PATCH", target.path, wanted))
            if rest:
                raise ApiError(f"not accepted by GitHub ({rest})", None)

        detail = differences(wanted, repo)
        items.append(Item(name, ", ".join(filter(None, (detail, note))), apply if detail else None))
    return items


def check_skipped(config: Config) -> None:
    """Refuse names that skip nothing, as a typing mistake would go unnoticed."""
    names = {*AREAS, *templates(), "LICENSE", "Topics",
             *(entry["name"] for kind in ("feature", "manual") for entry in load_catalog("features")[kind])}
    names.update(entry["name"] for entry in load_catalog("settings")["setting"])
    for kind in ("ruleset", "label", "environment"):
        names.update(f"{kind.capitalize()} {entry['name']}" for entry in load_catalog(f"{kind}s")[kind])
    unknown = set(config.skip) - names
    if unknown:
        raise GithubInitError(f"Nothing to skip with the name: {', '.join(sorted(unknown))}")


def plan_target(target: Target) -> Plan:
    config, skip = target.config, set(target.config.skip)

    def area(name: str, plan: Callable[[], list[Item]]) -> list[Item]:
        return [] if name in skip else [item for item in plan() if item.name not in skip]

    branches = area("branches", lambda: plan_branches(target))
    existing = read_rulesets(target) if not {"files", "rulesets"} <= skip else {}
    files = Files(target, required_checks(existing), skip)
    added = area("files", files.plan)
    checks = files.checks() if not target.created or "files" not in skip else []
    rulesets = area("rulesets", lambda: plan_rulesets(target, existing, checks))
    # The files of a new repository come before its other branches and before the rulesets.
    items = added + branches if target.created else branches + added
    items += rulesets
    items += area("settings", lambda: plan_settings(target, will_protect(target, rulesets, "develop")))
    items += area("settings", lambda: plan_topics(target))
    items += area("security", lambda: plan_features(target))
    items += area("labels", lambda: plan_labels(target))
    items += area("teams", lambda: plan_teams(target))
    items += area("environments", lambda: plan_environments(target))
    board = Board(target.github, config, config.project, target.repo) if config.project else None
    if board:
        items += board.plan()

    def manual_steps(planned: bool) -> list[ManualStep]:
        security = manual_features(target, skip) if "security" not in skip else []
        return files.manual_steps(planned) + security + (board.manual_steps(planned) if board else [])

    return Plan(items, manual_steps)


def make_plan(github: GitHub, config: Config, write: bool = False) -> Plan:
    """The plan for the repository. With `write`, a repository that is missing is created first."""
    check_skipped(config)
    repo = github.get(f"repos/{config.repository}")
    if repo is not None:
        if not repo.get("permissions", {}).get("admin"):
            raise GithubInitError(f"Admin rights on {config.repository} are needed to read and change its settings.")
        return plan_target(Target(github, config, repo))
    if config.create is None:
        raise GithubInitError(f"Repository {config.repository} not found on {config.host}. "
                              "To create it: --create private")
    # Planning first finds mistakes in the configuration before anything exists.
    new = NewRepository(github, config)
    plan = plan_target(Target(new, config, new.repo, created=True))
    if write:
        plan = plan_target(Target(github, config, create(github, new, config), created=True))
    return replace(plan, items=[Item("Repository", f"create ({config.create})", lambda: None), *plan.items])
