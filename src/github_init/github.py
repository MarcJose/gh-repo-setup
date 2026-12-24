# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
"""Access to the GitHub API through the GitHub CLI, which also handles the login."""

import json
import re
import shutil
import subprocess

from .errors import GithubInitError


class ApiError(GithubInitError):
    def __init__(self, message: str, status: int | None):
        super().__init__(message)
        self.status = status


class GitHub:
    def __init__(self, host: str):
        self.host = host
        self.gh = shutil.which("gh")
        if self.gh is None:
            raise GithubInitError("GitHub CLI (gh) not found, see https://cli.github.com")

    def request(self, method: str, path: str, body: dict | None = None):
        command = [self.gh, "api", "--include", "--hostname", self.host, "-X", method, path]
        if body is not None:
            command += ["--input", "-"]
        result = subprocess.run(
            command,
            input="" if body is None else json.dumps(body),
            capture_output=True,
            encoding="utf-8",
        )
        # With --include, the status and the headers come first: the messages of gh do not always have it.
        head, _, answer = result.stdout.partition("\n\n")
        if result.returncode != 0:
            message = result.stderr.strip() or f"gh exited with code {result.returncode}"
            status = re.match(r"HTTP/\S+ (\d{3})", head)
            raise ApiError(f"{method} {path}: {message}", int(status[1]) if status else None)
        return json.loads(answer) if answer.strip() else None

    def graphql(self, query: str, variables: dict) -> dict:
        try:
            return self.request("POST", "graphql", {"query": query, "variables": variables})["data"]
        except ApiError as error:
            if "scope" in str(error):
                raise ApiError(
                    f"{error}\nThe login may lack access to projects: gh auth refresh -h {self.host} -s project",
                    error.status) from error
            raise

    def list(self, path: str, key: str | None = None) -> list:
        """All pages of a list, which is in the field `key` if there is one."""
        found, page = [], 1
        while True:
            answer = self.request("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
            entries = answer[key] if key else answer
            found += entries
            if len(entries) < 100:
                return found
            page += 1

    def get(self, path: str, missing: tuple[int, ...] = (404,)):
        """Like request("GET"), but None if the answer has one of the statuses in `missing`."""
        try:
            return self.request("GET", path)
        except ApiError as error:
            if error.status in missing:
                return None
            raise
