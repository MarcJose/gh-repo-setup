# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Command line interface."""

import argparse
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .config import FLOWS, PERMISSIONS, PROFILES, VISIBILITIES, load_config
from .errors import RepoSetupError
from .github import ApiError, GitHub
from .items import Item, ManualStep
from .plan import AREAS, make_plan

OK, ERROR, WARNINGS, DEVIATIONS = 0, 1, 2, 3


def pair(text: str) -> tuple[str, str | bool]:
    """NAME=VALUE, where true and false are not texts."""
    name, separator, value = text.partition("=")
    if not name or not separator:
        raise argparse.ArgumentTypeError(f"expected NAME=VALUE, not '{text}'")
    return name, {"true": True, "false": False}.get(value, value)


def day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a date such as 2027-01-04, not '{text}'") from None


def build_parser() -> argparse.ArgumentParser:
    """The names of the options, their `dest`, are those of the configuration file."""
    parser = argparse.ArgumentParser(
        prog="gh repo-setup", allow_abbrev=False,
        description="Set up a GitHub repository for GitHub flow or Git flow, or check it.",
        epilog="Exit codes: 0 done, 1 error, 2 some settings failed, 3 --check found deviations.",
    )
    parser.add_argument("--version", action="version", version=f"gh-repo-setup {__version__}")
    parser.add_argument("repository", nargs="?", metavar="OWNER/REPO")
    parser.add_argument("--config", type=Path, metavar="FILE", help="default: ./gh-repo-setup.toml, if it exists")
    parser.add_argument("--host", help="GitHub host (default: github.com)")
    parser.add_argument("--flow", choices=FLOWS, help="default: github-flow")
    parser.add_argument("--profile", choices=PROFILES, help="default: default")
    parser.add_argument("--skip", action="append", metavar="NAME",
                        help=f"leave out an area ({', '.join(AREAS)}), a file, or a name from the output; repeatable")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only report deviations, change nothing")
    mode.add_argument("--dry-run", action="store_true", help="only show what would change")

    group = parser.add_argument_group("repository")
    group.add_argument("--create", choices=VISIBILITIES, help="create the repository if it does not exist")
    group.add_argument("--description", metavar="TEXT", help="what the repository is, for a new one")
    group.add_argument("--license", metavar="NAME", help="add this license, such as MIT")
    group.add_argument("--contact", metavar="TEXT", help="mail address for SECURITY.md and the Code of Conduct")
    group.add_argument("--topic", action="append", dest="topics", metavar="NAME", help="add a topic; repeatable")
    group.add_argument("--set", action="append", type=pair, dest="settings", metavar="NAME=VALUE",
                       help="a repository setting by its name in the API, such as has_wiki=true; repeatable")
    group.add_argument("--team", action="append", type=pair, dest="teams", metavar="TEAM=PERMISSION",
                       help=f"access of a team ({', '.join(PERMISSIONS)}); repeatable")

    group = parser.add_argument_group("rules")
    switch = argparse.BooleanOptionalAction
    group.add_argument("--reviews", type=int, metavar="N", help="approvals for a pull request")
    group.add_argument("--signed-commits", action=switch, help="take signed commits only (default: yes)")
    group.add_argument("--admin-bypass", action=switch,
                       help="let admins merge pull requests against the rules (default: no)")
    group.add_argument("--require-check", action="append", dest="checks", metavar="NAME",
                       help="require one more check, such as CodeQL; repeatable")
    group.add_argument("--retention-days", type=int, metavar="N", help="how long to keep logs and artifacts")

    group = parser.add_argument_group("releases")
    group.add_argument("--releases", action=switch,
                       help="changelog, release workflow and environment (default: yes)")
    group.add_argument("--reviewer", action="append", dest="reviewers", metavar="NAME",
                       help="user or ORGANIZATION/TEAM that approves releases; repeatable")

    group = parser.add_argument_group("project")
    group.add_argument("--project", metavar="TYPE", help="GitHub Project: kanban or scrum")
    group.add_argument("--project-title", metavar="TITLE", help="default: name of the repository")
    group.add_argument("--project-weeks", type=int, metavar="N", help="length of an iteration")
    group.add_argument("--project-count", type=int, metavar="N", help="iterations to create in advance")
    group.add_argument("--project-start", type=day, metavar="DATE",
                       help="first day of the first iteration (default: Monday of this week)")
    return parser


def report(label: str, item: Item) -> None:
    print(f"{label:<8} {item.name}" + (f": {item.detail}" if item.detail else ""))


def report_manual_steps(steps: list[ManualStep]) -> None:
    if not steps:
        return
    print("\nTo do by hand:")
    for number, step in enumerate(steps, 1):
        print(f"\n{number}. {step.title}\n   {step.url}")
        for click in step.clicks:
            print(f"   - {click}")


def run(items: list[Item], check: bool, dry_run: bool) -> int:
    changes = failed = blocked = 0
    for item in items:
        if item.blocked:
            blocked += 1
            report("open", item)
            continue
        if item.apply is None:
            report("ok", item)
            continue
        changes += 1
        if check or dry_run:
            report("differs" if check else "would", item)
            continue
        try:
            item.apply()
            report("changed", item)
        except ApiError as error:
            failed += 1
            report("failed", Item(item.name, str(error)))

    open_items = f", {blocked} open (see above)" if blocked else ""
    if check:
        print(f"\n{changes} deviation(s){open_items}")
        return DEVIATIONS if changes else OK
    if dry_run:
        print(f"\n{changes} change(s) planned{open_items}, nothing was changed")
        return OK
    print(f"\n{changes - failed} changed, {failed} failed{open_items}")
    return WARNINGS if failed else OK


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        options = {name: value for name, value in vars(args).items() if name not in ("config", "check", "dry_run")}
        config = load_config(args.config, options)
        print(f"{config.host}/{config.repository} ({config.flow}, profile {config.profile})\n")
        plan = make_plan(GitHub(config.host), config, write=not (args.check or args.dry_run))
        code = run(plan.items, args.check, args.dry_run)
        report_manual_steps(plan.manual_steps(args.check or args.dry_run))
        return code
    except RepoSetupError as error:
        print(f"Error: {error}", file=sys.stderr)
        return ERROR
