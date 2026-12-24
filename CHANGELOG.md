# Changelog

All notable changes to gh-repo-setup. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-24

The first release. gh-repo-setup sets up GitHub repositories for GitHub flow or Git flow, and checks
them.

### Features

- Runs as an extension of the GitHub CLI: `gh repo-setup`.
- Sets up the branches and the settings of a repository for GitHub flow or Git flow.
- Shows every change beforehand with `--dry-run`, and reports what differs with `--check`.
- Creates the repository on request, with documents, issue forms, workflows and a license. An existing
  repository gets the files it lacks through a pull request.
- Protects the branches and the release tags with rulesets, which only ever get stricter. `main`
  takes signed commits and merge commits only.
- Turns on Dependabot, secret scanning and code scanning, and limits what GitHub Actions may do.
- Turns off the wiki, and the Projects tab unless there is a project.
- Adds labels, access for teams, and an environment for releases.
- Leaves out what you name with `--skip`.
- Has a profile `compliance` with stricter settings, and takes your own values from
  `gh-repo-setup.toml`.
- Creates a GitHub Project on request: Kanban or Scrum. A project with the same
  title is used again and only completed.
- Names what the API of GitHub does not offer, with the link and what to click.
- Takes its settings and boards from TOML files, so that a new one needs no code.
- Keeps `develop` safe with Git flow: branches are deleted after a merge only if a ruleset protects it.
