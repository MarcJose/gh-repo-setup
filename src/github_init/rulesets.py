# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Rulesets. An existing one only gets stricter, and keeps what it has beyond the catalog."""

from .errors import GithubInitError
from .github import ApiError
from .items import Item, Target, load_catalog, show

# The role of admins, who may then merge a pull request that breaks the rules, but not push.
ADMINS = {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}
UNSIGNED = "pull requests with unsigned commits cannot be merged then, see signed_commits"
ACTIONS_APP = 15368  # GitHub Actions on github.com, so that no other app can report the checks


def select_rulesets(target: Target, checks: list[str]) -> list[dict]:
    """The rulesets that apply, with rules as the API has them, by their type."""
    config = target.config
    selected = []
    for entry in load_catalog("rulesets")["ruleset"]:
        branches = {f"refs/heads/{branch}" for branch in config.branches}
        refs = [ref for ref in entry["refs"] if entry["target"] == "tag" or ref in branches]
        conditions = entry.get("rules_when", {})
        rules = {kind: dict(parameters) for kind, parameters in entry["rules"].items()
                 if kind not in conditions or config.option(conditions[kind])}
        only_merge = rules.get("pull_request", {}).get("allowed_merge_methods") == ["merge"]
        if only_merge and config.settings.get("allow_merge_commit") is False:
            continue  # no way to merge would be left
        if "pull_request" in rules:
            rules["pull_request"]["required_approving_review_count"] = config.option("reviews")
        if entry.get("checks") and (checks or config.checks):
            app = {"integration_id": ACTIONS_APP} if config.host == "github.com" else {}
            rules["required_status_checks"] = {
                "strict_required_status_checks_policy": False,
                "required_status_checks": [{"context": check} | app for check in checks]
                + [{"context": check} for check in config.checks if check not in checks],
            }
        selected.append({"name": entry["name"], "target": entry["target"], "refs": refs, "rules": rules,
                         "bypass": [ADMINS] if config.admin_bypass and entry["target"] == "branch" else []})
    return selected


def stricter(name: str, wanted, actual):
    """The stricter one of two values of a parameter."""
    if actual is None:
        return wanted
    if name == "required_status_checks":
        present = {check["context"] for check in actual}
        return actual + [check for check in wanted if check["context"] not in present]
    if name == "allowed_merge_methods":
        return [method for method in actual if method in wanted] or wanted
    return max(wanted, actual)  # numbers, and True is more than False


def merge(wanted: dict, actual: dict | None) -> tuple[dict, list[str]]:
    """The ruleset to send, and what it changes."""
    if actual is None:
        actual = {"rules": [], "conditions": {}}
        changes = ["create"]
    else:
        changes = []
        if actual["target"] != wanted["target"]:
            raise GithubInitError(f"The ruleset {wanted['name']} is not for a {wanted['target']}. Rename or skip it.")
        if actual["enforcement"] != "active":
            changes.append(f"enforcement: {actual['enforcement']} -> active")

    names = (actual["conditions"] or {}).get("ref_name", {"include": [], "exclude": []})
    covered = set(names["include"])
    if "~ALL" in covered:
        covered.update(wanted["refs"])
    if "~DEFAULT_BRANCH" in covered:
        covered.add("refs/heads/main")
    missing = [ref for ref in wanted["refs"] if ref not in covered]
    excluded = [ref for ref in names["exclude"] if ref in wanted["refs"]]

    rules = [dict(rule) for rule in actual["rules"]]
    by_type = {rule["type"]: rule for rule in rules}
    altered = []
    for kind, parameters in wanted["rules"].items():
        if kind not in by_type:
            altered.append(f"add {kind}")
            rules.append({"type": kind} | ({"parameters": parameters} if parameters else {}))
            continue
        present = by_type[kind].get("parameters", {})
        merged = present | {name: stricter(name, value, present.get(name)) for name, value in parameters.items()}
        if merged != present:
            for name in parameters:
                before = present.get(name)
                if name == "required_status_checks" and merged[name] != before:
                    altered += [f"require {check['context']}" for check in merged[name] if check not in (before or [])]
                elif merged[name] != before:
                    altered.append(f"{name}: {show(before)} -> {show(merged[name])}")
            by_type[kind]["parameters"] = merged

    present = actual.get("bypass_actors") or []
    bypass = [actor for actor in wanted["bypass"] if (actor["actor_type"], actor["actor_id"])
              not in {(other["actor_type"], other["actor_id"]) for other in present}]
    if not changes or changes[0] != "create":
        changes += ["let admins bypass it in pull requests"] if bypass else []
        changes += [f"add {ref}" for ref in missing] + [f"do not exclude {ref}" for ref in excluded] + altered
    body = {
        "name": wanted["name"], "target": wanted["target"], "enforcement": "active", "rules": rules,
        "conditions": (actual["conditions"] or {}) | {"ref_name": {
            "include": names["include"] + missing,
            "exclude": [ref for ref in names["exclude"] if ref not in excluded],
        }},
    }
    if "bypass_actors" in actual or bypass:
        body["bypass_actors"] = present + bypass
    return body, changes


def read_rulesets(target: Target) -> dict[str, dict] | None:
    """The rulesets of the repository by name, or None if GitHub does not offer them for it."""
    try:
        found = target.github.list(f"{target.path}/rulesets?includes_parents=false")
    except ApiError as error:
        if error.status == 403:
            return None
        raise
    return {entry["name"]: target.github.request("GET", f"{target.path}/rulesets/{entry['id']}") for entry in found}


def required_checks(existing: dict[str, dict] | None) -> set[str]:
    return {
        check["context"]
        for ruleset in (existing or {}).values() if ruleset["enforcement"] == "active"
        for rule in ruleset["rules"] if rule["type"] == "required_status_checks"
        for check in rule["parameters"]["required_status_checks"]
    }


def plan_rulesets(target: Target, existing: dict[str, dict] | None, checks: list[str]) -> list[Item]:
    if existing is None:
        return [Item("Rulesets", "GitHub offers them for public repositories, and for private ones with a paid plan",
                     blocked=True)]
    items = []
    for wanted in select_rulesets(target, checks):
        actual = existing.get(wanted["name"])
        body, changes = merge(wanted, actual)

        def apply(wanted=wanted, actual=actual, body=body):
            if actual is None:
                answer = target.github.request("POST", f"{target.path}/rulesets", body)
            else:
                answer = target.github.request("PUT", f"{target.path}/rulesets/{actual['id']}", body)
            rest = merge(wanted, answer)[1]
            if rest:
                raise ApiError(f"not accepted by GitHub ({', '.join(rest)})", None)

        signed = {rule["type"] for rule in (actual or {"rules": []})["rules"]}
        detail = ", ".join(changes)
        if "required_signatures" in wanted["rules"] and "required_signatures" not in signed:
            detail += f" ({UNSIGNED})"
        items.append(Item(f"Ruleset {wanted['name']}", detail, apply if changes else None))
    return items


def will_protect(target: Target, items: list[Item], branch: str) -> bool:
    """Whether one of the planned rulesets keeps the branch from being deleted."""
    planned = {item.name for item in items if not item.blocked}
    return any(
        f"Ruleset {ruleset['name']}" in planned and "deletion" in ruleset["rules"]
        and f"refs/heads/{branch}" in ruleset["refs"]
        for ruleset in select_rulesets(target, [])
    )
