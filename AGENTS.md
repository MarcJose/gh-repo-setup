# Instructions for coding agents

gh-repo-setup sets up and checks GitHub repositories. This page has only what the documents do not say,
or what is easy to miss.

## Read first

| For | Read |
|---|---|
| setting up, the checks, commits | [CONTRIBUTING.md](CONTRIBUTING.md) |
| where code belongs, and why | [docs/architecture.md](docs/architecture.md) |
| what the user sees | [docs/usage.md](docs/usage.md) |
| a release | [RELEASING.md](RELEASING.md) |

## Principles

- What can be data stays data: a setting goes into `settings.toml`, a board into `boards.toml`.
- What is set is also checked, from the same entry.
- What the API cannot do is named in the output, with the link and what to click.
- The API of GitHub decides how something works, not memory: read its documentation or its schema.

## Making a change

1. Branch from `main`, with one subject for each pull request.
2. A fix needs a test of the behavior that failed. Take the fix out once and see the test fail.
3. Run `tests/check.py`.
4. Commit with `--signoff`.

## Leave to a person

- Merging, tags, releases and publishing.
- Pushing to `main`, force-pushing, and skipping the Git hooks.
- Running gh-repo-setup on a real repository without `--check` or `--dry-run`.

## Easy to miss

- `src/gh_repo_setup/templates/` holds the files for other repositories. The files of this repository,
  such as `.github/scripts/pr-lint.sh`, are similar, but not the same.
- With Git flow, never delete branches after a merge without a ruleset that protects `develop`.
- The output has ASCII characters only, as the console of Windows may not show others.
- No secrets or names of organizations in commits, issues and pull requests.
