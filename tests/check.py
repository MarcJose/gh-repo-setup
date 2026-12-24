#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Everything that has to pass before a commit. Used by the CI as well.

    tests/check.py [--tests | --texts]

--tests runs only the unit tests, which need nothing but Python. --texts runs only the rest: the
lints, the version, the tests of the tools, the license headers and the English of the documentation.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The other texts are templates or from others.
PROSE = ["README.md", "CONTRIBUTING.md", "RELEASING.md", "SECURITY.md", "AGENTS.md", "docs/usage.md",
         "docs/architecture.md", "docs/releases.md", "src/gh_repo_setup", "tests/check.py", "tests/python",
         "tools"]


def step(title):
    print(f"== {title}", flush=True)


def run(*command, **options):
    """Runs a command with its output on the terminal; a failing one ends the script."""
    status = subprocess.run(command, **options).returncode
    if status:
        print(f"Failed: {' '.join(map(str, command))}", file=sys.stderr)
        sys.exit(status)


def need(*tools):
    """The tools of the checks, before any of them runs: a missing one would stop them halfway."""
    missing = [tool for tool in tools if not shutil.which(tool)]
    if missing:
        print(f"The checks need: {' '.join(missing)}", file=sys.stderr)
        sys.exit(1)


def tests():
    step("Unit tests")
    run(sys.executable, "-m", "unittest", "discover", "tests/python", env=dict(os.environ, PYTHONPATH="src"))


def vale_needs_sync():
    """Whether Vale, from 3.27 on, still lacks the grammars that find the comments in code."""
    if (ROOT / ".vale" / "styles" / "config" / "grammars").is_dir():
        return False
    version = subprocess.run(["vale", "--version"], capture_output=True, text=True).stdout
    found = re.search(r"(\d+)\.(\d+)", version)
    return bool(found) and (int(found[1]), int(found[2])) >= (3, 27)


def texts():
    step("Python lints")
    run("ruff", "check", "src", "tests", "tools")
    step("Tools")
    run(sys.executable, "tools/release.py", "--check")
    run(sys.executable, "tests/release_test.py")
    run(sys.executable, "tests/update_pins_test.py")
    step("License headers")
    run("reuse", "lint", "--lines")
    step("Prose")
    if vale_needs_sync():
        run("vale", "sync")
    # Boards are texts for the projects of others, not documentation.
    run("vale", "--no-wrap", "--glob=!**/{boards,templates}/*", *PROSE)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    only = parser.add_mutually_exclusive_group()
    only.add_argument("--tests", action="store_true", help="only the unit tests")
    only.add_argument("--texts", action="store_true", help="only lints, license headers and prose")
    arguments = parser.parse_args()
    os.chdir(ROOT)
    if not arguments.tests:
        need("git", "git-cliff", "ruff", "reuse", "vale")
        texts()
    if not arguments.texts:
        tests()
    print("All checks passed.")


if __name__ == "__main__":
    main()
