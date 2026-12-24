#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""The checks of .github/workflows/security.yml, run on your own computer:

    tools/security.py

Secrets in the whole history (`gitleaks`, `trufflehog`), the workflows and those of the templates
(`actionlint`, `zizmor`) and the shell scripts (`shellcheck`). gh-repo-setup has no dependencies to
check. A tool that is not installed is skipped and reported.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
skipped = []


def have(tool):
    if shutil.which(tool):
        return True
    skipped.append(tool)
    print(f"(skipped: {tool} is not installed)", flush=True)
    return False


def run(*command):
    """Runs a check; a failing one ends the script with its status."""
    status = subprocess.run(command, cwd=ROOT).returncode
    if status:
        sys.exit(status)


def main():
    os.chdir(ROOT)
    print("== Secrets", flush=True)
    if have("gitleaks"):
        run("gitleaks", "git", "--no-banner", "--redact", "--verbose", "--exit-code", "1",
            "--log-level", "warn", ".")
    # Not `--no-update`: the `trufflehog-bin` package of the AUR passes it already and refuses it
    # twice.
    if have("trufflehog"):
        run("trufflehog", "git", ROOT.as_uri(), "--results=verified,unknown", "--fail",
            "--log-level=-1")

    print("== Workflows", flush=True)
    if have("actionlint"):
        workflows = sorted(str(path) for folder in ("", "src/gh_repo_setup/templates/")
                           for path in Path(folder, ".github/workflows").glob("*.yml"))
        run("actionlint", *workflows)
    # Without a token `zizmor` leaves out the audits that ask GitHub.
    if have("zizmor"):
        run("zizmor", "--offline", ".github", "src/gh_repo_setup/templates/.github/workflows")

    print("== Shell scripts", flush=True)
    if have("shellcheck"):
        scripts = subprocess.run(["git", "ls-files", "-z", "*.sh", ".githooks/*", "gh-repo-setup"], check=True,
                                 capture_output=True, text=True).stdout.split("\0")
        # Without those deleted since the last commit.
        run("shellcheck", "-x", *[script for script in scripts if Path(script).is_file()])

    if skipped:
        print("Security checks passed, but these were skipped: " + " ".join(skipped))
    else:
        print("Security checks passed.")


if __name__ == "__main__":
    main()
