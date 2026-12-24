# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Security features and rules for GitHub Actions, as features.toml describes them."""

import time

from .github import ApiError
from .items import Item, ManualStep, Target, differences, load_catalog


def read(target: Target, feature: dict) -> dict | None:
    """The current state, or None if the feature is off."""
    if not feature["path"]:
        return target.github.request("GET", target.path)
    try:
        return target.github.request("GET", f"{target.path}/{feature['path']}") or {}
    except ApiError as error:
        # 409: the list of allowed actions, while all of them are allowed.
        if error.status in (404, 409):
            return None
        raise


def deviation(feature: dict, state: dict | None) -> str:
    if state is None:
        return "off -> on"
    return differences(feature.get("want", {}), state)


def plan_features(target: Target) -> list[Item]:
    items = []
    for feature in load_catalog("features")["feature"]:
        if target.repo["visibility"] not in feature.get("visibility", [target.repo["visibility"]]):
            continue
        if "option" in feature:
            want = {field: getattr(target.config, name) for field, name in feature["option"].items()}
            if None in want.values():
                continue
            feature = feature | {"want": want}

        def apply(feature=feature):
            body = feature.get("send", feature.get("want"))
            if feature.get("keep"):
                state = read(target, feature) or {}
                body = body | {name: state.get(name, []) for name in feature["keep"]}
            path = "/".join(filter(None, (target.path, feature["path"])))
            target.github.request(feature["method"], path, body or None)
            if not feature.get("verify", True):
                return
            for wait in (0, 1, 2):
                time.sleep(wait)
                rest = deviation(feature, read(target, feature))
                if not rest:
                    return
            raise ApiError(f"not accepted by GitHub ({rest})", None)

        try:
            detail = deviation(feature, read(target, feature))
        except ApiError as error:
            if error.status != 403:
                raise
            items.append(Item(feature["name"], "GitHub does not offer it for this repository", blocked=True))
            continue
        items.append(Item(feature["name"], detail, apply if detail else None))
    return items


def manual_features(target: Target, skip: set[str]) -> list[ManualStep]:
    """What the API does not offer. Whether it is done is unknown, so it is named until it is skipped."""
    config = target.config
    return [
        ManualStep(step["title"], f"https://{config.host}/{config.repository}/{step['path']}",
                   (*step["clicks"], f"GitHub does not tell whether it is done. Afterwards, skip '{step['name']}'."))
        for step in load_catalog("features")["manual"] if step["name"] not in skip
    ]
