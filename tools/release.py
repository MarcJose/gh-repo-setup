#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Prepares a release, or checks that the version is the same everywhere.

    tools/release.py [VERSION] [--dry-run]   raise the version, write the changelog, commit
    tools/release.py --finish VERSION        tag the release once it is merged into main
    tools/release.py --check [--tag vX.Y.Z]  the version agrees everywhere (and with a tag)
    tools/release.py --notes VERSION         the changelog section of a release

src/gh_repo_setup/__init__.py holds the version, and the package takes it from there. This tool also
writes it into the documents that name the files of the latest release, and the section of the
release into CHANGELOG.md. Without VERSION, git-cliff picks the next one from the
Conventional Commits since the last release; a version without a tag is kept.
A changelog section that exists already, written by hand, is kept and dated.

main takes changes through pull requests only, so the release is committed on the branch
release/VERSION, made from main if the release starts there, and not pushed. Once the pull
request of that branch is merged, --finish tags the merge on main; pushing the tag starts the
release workflow. Tags of releases cannot move, so the tag waits for the merge.

A pre-release such as 1.2.0-rc.1 takes the notes of the section of 1.2.0 if there is one,
which stays unreleased. The documents stay at the latest release.
"""

import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "gh_repo_setup" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
# What users copy from, with the files or the version of the latest release.
DOCUMENTS = {name: ROOT / name for name in ("docs/releases.md", ".github/ISSUE_TEMPLATE/bug.yml")}
# The files that hold the version, which the release commits.
FILES = (SOURCE, CHANGELOG, *DOCUMENTS.values())

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?$")
SOURCE_VERSION = re.compile(r'^__version__ = "([^"]+)"', re.MULTILINE)
# As in the name of a file, such as gh_repo_setup-1.2.0.tar.gz, or as the program tells it: gh-repo-setup 1.2.0.
NAMED = re.compile(r"\b(gh[-_]repo[-_]setup[- ])(\d+\.\d+\.\d+)\b")
SECTION = re.compile(r"^## \[([^\]]+)\](?: - (\S+))?$", re.MULTILINE)


def run(*command):
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    if result.returncode != 0:
        sys.exit(f"release: {' '.join(command)} failed:\n{result.stderr}")
    return result.stdout.strip()


def read(path):
    return path.read_text(encoding="utf-8")


def save(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


def first(pattern, text, what):
    match = pattern.search(text)
    if not match:
        sys.exit(f"release: {what} not found")
    return match


def key(version):
    """Orders versions; a pre-release comes before its release."""
    major, minor, patch = (int(part) for part in SEMVER.match(version).groups())
    return (major, minor, patch, "-" not in version, version)


def base(version):
    """The release of a pre-release, or the version itself."""
    return version.split("-", 1)[0]


def check(tag=None):
    """Returns the problems; with a tag, also those that keep it from being released."""
    version = first(SOURCE_VERSION, read(SOURCE), "the version in __init__.py").group(1)
    noted, date = first(SECTION, read(CHANGELOG), "a section in the changelog").groups()

    problems = []
    if not SEMVER.match(version):
        problems.append(f"{version} in __init__.py is no Semantic Version")
    # A pre-release may stand under the unreleased section of its release.
    borrowed = version != base(version) and noted == base(version) and date == "unreleased"
    if noted != version and not borrowed:
        problems.append(f"the changelog has version {noted}, __init__.py {version}")
    for name, document in DOCUMENTS.items():
        named = {match.group(2) for match in NAMED.finditer(read(document))}
        # A pre-release leaves them at the latest release, whichever that is.
        if len(named) != 1 or (version == base(version) and named != {version}):
            problems.append(f"{name} names version {', '.join(sorted(named)) or 'none'}, __init__.py {version}")
    dated = date not in (None, "unreleased")
    if tag is not None:
        if tag != f"v{version}":
            problems.append(f"the tag {tag} does not name version {version}")
        if not dated and not borrowed:
            problems.append(f"the changelog section of {version} has no date")
    return problems


def notes(version):
    """The body of the changelog section of a version; for a pre-release without one, that
    of its release."""
    text = read(CHANGELOG)
    sections = list(SECTION.finditer(text))
    for wanted in dict.fromkeys((version, base(version))):
        for index, section in enumerate(sections):
            if section.group(1) == wanted:
                end = sections[index + 1].start() if index + 1 < len(sections) else len(text)
                return text[section.end():end].strip() + "\n"
    sys.exit(f"release: CHANGELOG.md has no section for {version}")


def published_versions():
    """The versions with a tag on GitHub. A tag that exists only in this clone is no release."""
    tags = re.findall(r"refs/tags/v(\S+)$", run("git", "ls-remote", "--tags", "--refs", "origin", "v*"), re.MULTILINE)
    return {tag for tag in tags if SEMVER.match(tag)}


def next_version(current, published):
    if current not in published:
        return current
    bumped = run("git", "cliff", "--bumped-version").removeprefix("v")
    if bumped == current:
        sys.exit("release: no commit since the last release would go into the changelog")
    return bumped


def changelog_section(version, date):
    text = read(CHANGELOG)
    sections = {section.group(1): section for section in SECTION.finditer(text)}
    if version != base(version) and base(version) in sections:
        return text
    if existing := sections.get(version):
        return text[: existing.start()] + f"## [{version}] - {date}" + text[existing.end():]
    generated = run("git", "cliff", "--unreleased", "--tag", f"v{version}", "--strip", "all")
    generated = SECTION.sub(f"## [{version}] - {date}", generated, count=1)
    if not SECTION.search(generated):
        generated = f"## [{version}] - {date}\n\nNo changes worth noting."
    position = min((section.start() for section in sections.values()), default=len(text))
    return text[:position] + generated.strip() + "\n\n" + text[position:]


def write(version, date):
    save(SOURCE, SOURCE_VERSION.sub(f'__version__ = "{version}"', read(SOURCE), count=1))
    if version == base(version):
        for document in DOCUMENTS.values():
            save(document, NAMED.sub(rf"\g<1>{version}", read(document)))
    save(CHANGELOG, changelog_section(version, date))


def release(requested, dry_run):
    if not dry_run and run("git", "status", "--porcelain"):
        sys.exit("release: commit or stash the changes first")
    problems = check()
    if problems:
        sys.exit("release: the version disagrees before the release:\n  " + "\n  ".join(problems))
    current = first(SOURCE_VERSION, read(SOURCE), "the version in __init__.py").group(1)
    published = published_versions()
    version = requested or next_version(current, published)
    if not SEMVER.match(version):
        sys.exit(f"release: {version} is no Semantic Version such as 1.2.3")
    # Before the release of the version in __init__.py, its pre-releases may come.
    unreleased = base(version) == current and current not in published
    if (key(version) < key(current) and not unreleased) or any(key(version) <= key(old) for old in published):
        sys.exit(f"release: {version} is not newer than {current} and the released versions")
    date = datetime.datetime.now(datetime.UTC).date().isoformat()
    if dry_run:
        print(f"Would release {version} on {date}.")
        return

    branch = run("git", "branch", "--show-current")
    if branch == "main":
        branch = f"release/{version}"
        run("git", "switch", "--quiet", "--create", branch)
    elif branch != f"release/{version}":
        print(f"note: releasing from {branch or 'a detached HEAD'}, not main")
    write(version, date)
    problems = check(f"v{version}")
    if problems:
        sys.exit("release: the files disagree after the update:\n  " + "\n  ".join(problems))
    run("git", "add", *(str(path.relative_to(ROOT)) for path in FILES))
    run("git", "commit", "--quiet", "--signoff", "-m", f"chore(release): {version}")
    print(f"Committed {version} on {branch or 'a detached HEAD'}. Look over the commit, then:")
    print(f"    git push origin {branch or 'HEAD'}")
    print(f"    gh pr create --base main --title 'chore(release): {version}'")
    print(f"and once the pull request is merged, on main: tools/release.py --finish {version}")


def finish(version):
    """Tags the merged release on main, as the commit there is the one that is published."""
    tag = f"v{version}"
    if run("git", "branch", "--show-current") != "main":
        sys.exit("release: switch to main first, where the release is merged")
    if run("git", "status", "--porcelain"):
        sys.exit("release: commit or stash the changes first")
    run("git", "fetch", "--quiet", "--tags", "origin", "main")
    if run("git", "rev-parse", "HEAD") != run("git", "rev-parse", "FETCH_HEAD"):
        sys.exit("release: main differs from origin/main; pull it first, so the tag names what is published")
    if run("git", "tag", "--list", tag):
        sys.exit(f"release: the tag {tag} exists already")
    problems = check(tag)
    if problems:
        sys.exit(f"release: main is not at {version}:\n  " + "\n  ".join(problems))
    # Verbatim, or Git would take the headings of the notes for comments and drop them.
    message = f"gh-repo-setup {version}\n\n{notes(version)}"
    run("git", "tag", "--annotate", "--cleanup=verbatim", tag, "-m", message)
    print(f"Tagged {tag} on main. Publish it with:")
    print(f"    git push origin {tag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", nargs="?", help="the version to release, such as 1.2.0")
    parser.add_argument("--dry-run", action="store_true", help="only say which version would be released")
    parser.add_argument("--check", action="store_true", help="check that the version agrees everywhere")
    parser.add_argument("--tag", help="with --check: the tag being released")
    parser.add_argument("--notes", metavar="VERSION", help="print the changelog section of VERSION")
    parser.add_argument("--finish", metavar="VERSION", help="tag VERSION once its pull request is merged")
    arguments = parser.parse_args()
    if arguments.check:
        problems = check(arguments.tag)
        for problem in problems:
            print(f"version: {problem}", file=sys.stderr)
        sys.exit(1 if problems else 0)
    if arguments.notes:
        sys.stdout.write(notes(arguments.notes))
    elif arguments.finish:
        finish(arguments.finish)
    else:
        release(arguments.version, arguments.dry_run)


if __name__ == "__main__":
    main()
