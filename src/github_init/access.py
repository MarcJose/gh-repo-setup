# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Topics, labels, teams and environments. What exists beyond the configuration stays."""

from .errors import GithubInitError
from .items import Item, Target, load_catalog


def plan_topics(target: Target) -> list[Item]:
    if not target.config.topics:
        return []
    present = target.repo.get("topics", [])
    missing = [topic for topic in target.config.topics if topic not in present]

    def apply():
        target.github.request("PUT", f"{target.path}/topics", {"names": present + missing})

    return [Item("Topics", f"add {', '.join(missing)}" if missing else "", apply if missing else None)]


def plan_labels(target: Target) -> list[Item]:
    present = {label["name"].lower() for label in target.github.list(f"{target.path}/labels")}
    items = []
    for label in load_catalog("labels")["label"]:
        missing = label["name"].lower() not in present
        items.append(Item(
            f"Label {label['name']}", "create" if missing else "",
            (lambda label=label: target.github.request("POST", f"{target.path}/labels", label)) if missing else None,
        ))
    return items


def plan_teams(target: Target) -> list[Item]:
    teams = target.config.teams
    if not teams:
        return []
    if not target.in_organization:
        raise GithubInitError("Teams exist in organizations only, but the repository belongs to a user.")
    owner = target.repo["owner"]["login"]
    present = {team["slug"]: team["permission"] for team in target.github.list(f"{target.path}/teams")}
    items = []
    for slug, permission in teams.items():
        address = f"orgs/{owner}/teams/{slug}"
        if slug not in present and target.github.get(address) is None:
            raise GithubInitError(f"The organization {owner} has no team '{slug}', or you cannot see it.")
        differs = present.get(slug) != permission

        def apply(address=address, permission=permission):
            target.github.request("PUT", f"{address}/{target.path}", {"permission": permission})

        items.append(Item(f"Team {slug}", f"{present.get(slug, 'none')} -> {permission}" if differs else "",
                          apply if differs else None))
    return items


def find_reviewers(target: Target) -> list[dict]:
    """Those of the configuration, or else the user who owns the repository."""
    names = target.config.reviewers
    if names is None:
        names = [] if target.in_organization else [target.repo["owner"]["login"]]
    reviewers = []
    for name in names:
        organization, _, team = name.rpartition("/")
        found = target.github.get(f"orgs/{organization}/teams/{team}" if organization else f"users/{name}")
        if found is None:
            raise GithubInitError(f"The reviewer '{name}' does not exist, or you cannot see it.")
        reviewers.append({"type": "Team" if organization else "User", "id": found["id"]})
    return reviewers


def plan_environments(target: Target) -> list[Item]:
    items = []
    for entry in load_catalog("environments")["environment"]:
        if "when" in entry and not target.config.option(entry["when"]):
            continue
        name = f"Environment {entry['name']}"
        address = f"{target.path}/environments/{entry['name']}"
        policies = f"{address}/deployment-branch-policies"
        actual = target.github.get(address) or {}
        rules = {rule["type"]: rule for rule in actual.get("protection_rules", [])}
        approval = rules.get("required_reviewers", {})
        reviewers = [{"type": reviewer["type"], "id": reviewer["reviewer"]["id"]}
                     for reviewer in approval.get("reviewers", [])]
        # GitHub offers approvals for public repositories only, unless on an Enterprise plan.
        added = [one for one in find_reviewers(target) if one not in reviewers] if target.public else []
        custom = (actual.get("deployment_branch_policy") or {}).get("custom_branch_policies")
        allowed = [(kind, pattern) for kind in ("tag", "branch")
                   for pattern in entry.get("tags" if kind == "tag" else "branches", [])]
        if custom:
            present = {(policy.get("type", "branch"), policy["name"])
                       for policy in target.github.list(policies, "branch_policies")}
            allowed = [policy for policy in allowed if policy not in present]

        changes = [] if actual else ["create"]
        if added:
            changes.append(f"{len(added)} more reviewer(s)")
        changes += [f"allow {kind} {pattern}" for kind, pattern in allowed]

        def apply(address=address, policies=policies, rules=rules, approval=approval, allowed=allowed,
                  reviewers=reviewers + added, settings=bool(added or not custom)):
            if settings:
                body = {"deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}
                # What exists has to be sent again, or it would be reset. But without a plan that has these
                # rules, GitHub refuses even their empty values.
                if "wait_timer" in rules:
                    body["wait_timer"] = rules["wait_timer"]["wait_timer"]
                if reviewers:
                    body |= {"reviewers": reviewers, "prevent_self_review": approval.get("prevent_self_review", False)}
                target.github.request("PUT", address, body)
            for kind, pattern in allowed:
                target.github.request("POST", policies, {"name": pattern, "type": kind})

        items.append(Item(name, ", ".join(changes), apply if changes else None))
    return items
