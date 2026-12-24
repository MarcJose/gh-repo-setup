# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""The files from templates/. A new repository gets them directly, others through a pull request."""

import base64
import re
from collections.abc import Iterator
from datetime import date
from importlib import resources
from pathlib import PurePosixPath

from .config import FLOWS
from .errors import RepoSetupError
from .github import ApiError
from .items import Item, ManualStep, Target, load_catalog

BRANCH = "chore/gh-repo-setup"
TITLE = "chore: add the files of the repository setup"
FOLDERS = ("", ".github", "docs")  # where GitHub looks for documents
COMMIT = """mutation($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) { commit { oid } } }"""


def templates() -> dict[str, str]:
    """The text of each template by its path."""
    def walk(folder, prefix: str) -> Iterator[tuple[str, str]]:
        for entry in folder.iterdir():
            if entry.is_dir():
                yield from walk(entry, f"{prefix}{entry.name}/")
            else:
                yield prefix + entry.name, entry.read_text(encoding="utf-8")

    return dict(sorted(walk(resources.files(__package__).joinpath("templates"), "")))


def render(text: str, flags: set[str], values: dict[str, str], ecosystems: list[str] = ()) -> str:
    """Fill in a template; templates.toml describes what it can contain."""
    lines = iter(text.splitlines(keepends=True))

    def block(nested: bool) -> list:
        parts = []
        for line in lines:
            if line.startswith("#@end"):
                if nested:
                    return parts
                raise ValueError("#@end without a beginning")
            if line.startswith("#@"):
                parts.append((line.split(), block(True)))
            else:
                parts.append(line)
        if nested:
            raise ValueError("#@end is missing")
        return parts

    def fill(parts: list, values: dict[str, str]) -> str:
        result = ""
        for part in parts:
            if isinstance(part, str):
                result += re.sub(r"\{\{([A-Z_]+)\}\}", lambda match: values[match[1]], part)
                continue
            (kind, name), inner = part
            if kind == "#@each" and name == "ECOSYSTEM":
                result += "".join(fill(inner, values | {name: ecosystem}) for ecosystem in ecosystems)
            elif kind != "#@if":
                raise ValueError(f"unknown line {kind} {name}")
            elif name in flags:
                result += fill(inner, values)
        return result

    return fill(block(False), values)


def is_there(path: str, rule: dict, present: set[str]) -> bool:
    """Whether the repository has the file, or another one in its place."""
    folder = rule.get("folder")
    if path in present or (folder and any(name.startswith(folder) for name in present)):
        return True
    paths = [PurePosixPath(name) for name in present]
    found = {("" if str(path.parent) == "." else str(path.parent), path.stem.lower()) for path in paths}
    return any((place, name) in found for place in FOLDERS for name in rule.get("instead", []))


class Files:
    def __init__(self, target: Target, already_required: set[str], skip: set[str]):
        self.target = target
        self.base = target.config.branches[-1]
        self.url = None  # of the pull request
        self.catalog = load_catalog("templates")
        self.present = set() if target.created else self.read_tree()
        self.missing = self.select(already_required, skip)
        self.outdated, self.stale = ([], {}) if "files" in skip else self.of_other_flow(skip)

    def read_tree(self) -> set[str]:
        for branch in dict.fromkeys((self.base, "main")):
            tree = self.target.github.get(f"{self.target.path}/git/trees/{branch}?recursive=1", missing=(404, 409))
            if tree:
                if tree.get("truncated"):
                    raise RepoSetupError("The repository has too many files to list. Leave this out: --skip files")
                return {entry["path"] for entry in tree["tree"]}
        return set()

    def select(self, already_required: set[str], skip: set[str]) -> list[str]:
        """The paths of the templates that the repository needs."""
        config, rules, chosen = self.target.config, self.catalog["files"], []
        candidates = [*templates(), *(["LICENSE"] if config.license else [])]
        for path in candidates:
            rule = rules.get(path, {})
            checks = set(rule.get("checks", []))
            if path in skip or ("when" in rule and not config.option(rule["when"])):
                continue
            if is_there(path, rule, self.present) or (checks and checks <= already_required):
                continue
            chosen.append(path)
        return [path for path in chosen if rules.get(path, {}).get("with", path) in chosen]

    def checks(self) -> list[str]:
        """The checks to require: those of workflows that run for every pull request already."""
        found = []
        for path, rule in self.catalog["files"].items():
            for check in rule.get("checks", []):
                if path in self.present:
                    text = self.read(path)
                    job = re.search(rf"^  {re.escape(check)}:", text, re.MULTILINE)
                    if job and "pull_request:" in text and not re.search(r"^\s+paths(-ignore)?:", text, re.MULTILINE):
                        found.append(check)
                elif self.target.created and path in self.missing:
                    found.append(check)
        return found

    def read(self, path: str) -> str:
        for branch in dict.fromkeys((self.base, "main")):
            found = self.target.github.get(f"{self.target.path}/contents/{path}?ref={branch}")
            if found:
                return base64.b64decode(found["content"]).decode("utf-8", "replace")
        return ""

    def contents(self) -> dict[str, str]:
        return {path: self.license() if path == "LICENSE" else self.fill(path, self.target.config.flow)
                for path in self.missing + self.outdated}

    def fill(self, path: str, flow: str) -> str:
        config, target = self.target.config, self.target
        owner, name = config.repository.split("/")
        site = f"https://{config.host}/{config.repository}"
        maintainers = f"the maintainers through [their profile](https://{config.host}/{owner})"
        contact = config.contact and (f"[{config.contact}](mailto:{config.contact})"
                                      if re.fullmatch(r"[^\s@/]+@[^\s@/]+", config.contact) else config.contact)
        ways = [f"- through GitHub, under [Security]({site}/security/advisories/new)"] if target.public else []
        if contact or not ways:
            ways.append(f"- to {contact or maintainers}")
        flags = {flow.upper().replace("-", "_"), "PUBLIC" if target.public else "PRIVATE",
                 "RELEASES" if config.releases else "NO_RELEASES"}
        if config.signed_commits:
            flags.add("SIGNED")
        if config.settings.get("allow_merge_commit") is not False:
            flags.add("MERGE_COMMITS")
        if "LICENSE" in self.missing or is_there("LICENSE", self.catalog["files"]["LICENSE"], self.present):
            flags.add("LICENSE")
        values = {
            "REPO": name, "OWNER": owner, "HOST": config.host,
            "DESCRIPTION": config.description or target.repo.get("description") or "TODO: what this is, and for whom.",
            "SECURITY_CONTACT": "\n".join(ways), "CONDUCT_CONTACT": contact or maintainers,
        }
        ecosystems = ["github-actions"] + [
            ecosystem for ecosystem, files in self.catalog["ecosystems"].items() if self.present.intersection(files)]
        return render(templates()[path], flags, values, ecosystems)

    def of_other_flow(self, skip: set[str]) -> tuple[list[str], dict[str, tuple[list[str], list[str]]]]:
        """Files made from a template for the other flow: those that nobody changed since, which can be
        replaced, and for the others the lines to remove and those to add."""
        unchanged, changed = [], {}
        flow = self.target.config.flow
        other = next(name for name in FLOWS if name != flow)
        for path in templates():
            if path not in self.present or path in skip:
                continue
            wanted, former = (self.fill(path, name).splitlines() for name in (flow, other))
            if wanted == former:
                continue
            current = self.read(path).splitlines()
            if current == former:
                unchanged.append(path)
                continue
            lines = set(current)
            common = set(wanted) & set(former)
            if len(common & lines) * 2 < len(common):
                continue  # not from the template
            remove = [line for line in former if line in lines and line not in wanted]
            add = [line for line in wanted if line not in lines and line not in former]
            if remove or add:
                changed[path] = remove, add
        return unchanged, changed

    def license(self) -> str:
        target = self.target
        found = target.github.get(f"licenses/{target.config.license.lower()}")
        if found is None:
            raise RepoSetupError(f"GitHub does not know the license '{target.config.license}'.")
        owner = target.config.repository.split("/")[0]
        holder = (target.github.get(f"users/{owner}") or {}).get("name") or owner
        return found["body"].replace("[year]", str(date.today().year)).replace("[fullname]", holder)

    def plan(self) -> list[Item]:
        if not self.missing and not self.outdated:
            return [Item("Files")]
        if self.target.created:
            contents = self.contents()
            return [Item("Files", f"add {', '.join(self.missing)}", lambda: self.commit(contents, "main"))]
        owner = self.target.config.repository.split("/")[0]
        found = self.target.github.get(f"{self.target.path}/pulls?state=open&head={owner}:{BRANCH}")
        if found:
            self.url = found[0]["html_url"]
            return [Item("Files", f"wait in the pull request {self.url}", blocked=True)]
        contents = self.contents()
        return [Item("Files", f"pull request with {', '.join(contents)}", lambda: self.propose(contents))]

    def commit(self, contents: dict[str, str], branch: str) -> None:
        # Commits made this way have a signature of GitHub. The sign-off is what pr-lint asks for.
        github, user = self.target.github, self.target.github.request("GET", "user")
        head = github.request("GET", f"{self.target.path}/git/ref/heads/{branch}")["object"]["sha"]
        mail = f"{user['id']}+{user['login']}@users.noreply.github.com"
        additions = [{"path": path, "contents": base64.b64encode(text.encode()).decode()}
                     for path, text in contents.items()]
        try:
            github.graphql(COMMIT, {"input": {
                "branch": {"repositoryNameWithOwner": self.target.config.repository, "branchName": branch},
                "expectedHeadOid": head,
                "message": {"headline": TITLE, "body": f"Signed-off-by: {user.get('name') or user['login']} <{mail}>"},
                "fileChanges": {"additions": additions},
            }})
        except ApiError as error:
            raise ApiError(f"{error}\nWorkflow files need a login with this right: "
                           f"gh auth refresh -h {self.target.config.host} -s workflow", error.status) from error

    def propose(self, contents: dict[str, str]) -> None:
        github, path = self.target.github, self.target.path
        head = github.request("GET", f"{path}/git/ref/heads/{self.base}")["object"]["sha"]
        github.request("POST", f"{path}/git/refs", {"ref": f"refs/heads/{BRANCH}", "sha": head})
        try:
            self.commit(contents, BRANCH)
        except ApiError:
            github.request("DELETE", f"{path}/git/refs/heads/{BRANCH}")
            raise
        self.url = github.request("POST", f"{path}/pulls", {
            "title": TITLE, "head": BRANCH, "base": self.base,
            "body": "The files that this repository did not have yet, or had for the other flow. "
                    "Look for `TODO` before you merge.",
        })["html_url"]

    def manual_steps(self, planned: bool) -> list[ManualStep]:
        steps = []
        if self.url:
            steps.append(ManualStep("Merge the pull request with the files", self.url, (
                "Fill in the places marked with TODO.",
                "Merge it.",
                "Run gh-repo-setup again, so that the checks of the new workflows become required.",
            )))
        config = self.target.config
        for path, (remove, add) in self.stale.items():
            steps.append(ManualStep(
                f"Adapt {path}, which is still for the other flow",
                f"https://{config.host}/{config.repository}/edit/{self.base}/{path}",
                tuple([f"Remove: {line.strip()}" for line in remove if line.strip()]
                      + [f"Add: {line.strip()}" for line in add if line.strip()]),
            ))
        return steps
