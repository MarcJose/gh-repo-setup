# gh-repo-setup

[![CI](https://github.com/MarcJose/gh-repo-setup/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/MarcJose/gh-repo-setup/actions/workflows/ci.yml?query=branch%3Amain)
[![Security](https://github.com/MarcJose/gh-repo-setup/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/MarcJose/gh-repo-setup/actions/workflows/security.yml?query=branch%3Amain)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/MarcJose/gh-repo-setup/badge)](https://scorecard.dev/viewer/?uri=github.com/MarcJose/gh-repo-setup)
[![License: MIT](https://img.shields.io/github/license/MarcJose/gh-repo-setup)](LICENSE)

gh-repo-setup sets up GitHub repositories for GitHub flow or Git flow, and checks whether they still
are as they should be. It is an extension of the [GitHub CLI](https://cli.github.com), written in
Python without further packages.

```console
$ gh repo-setup acme/demo --flow git-flow --dry-run
github.com/acme/demo (git-flow, profile default)

ok       Branch main
would    Branch develop: create from main
ok       Default branch
ok       Squash merging
would    Merge commits: allow_merge_commit: false -> true

2 change(s) planned, nothing was changed
```

The output here is shortened.

## What it does

- **Two flows.** GitHub flow has `main` only, Git flow has `main` and `develop`. Both
  merge into `main` with a merge commit, and you can change that.
- **Shows before it acts.** `--dry-run` names every change, with the value now and the value after.
- **Checks.** `--check` reports what differs and changes nothing. Its exit code fits a CI.
- **Protects.** Rulesets guard the branches and the release tags. An existing one only gets stricter.
- **Brings the files.** Documents, issue forms and workflows come along where the repository has none
  of its own, through a pull request if it exists already.
- **Turns on security features.** Among them are Dependabot, secret scanning and code scanning.
- **Creates a board.** On request, a GitHub Project comes along: Kanban or Scrum.
- **Says what is left.** For what the API of GitHub does not offer, it prints the link and what to
  click.
- **Grows without code.** A new setting, ruleset, label or board is an entry in a TOML file.

## Install

gh-repo-setup needs the GitHub CLI and Python 3.11 or newer:

```sh
gh auth login --scopes repo,read:org,workflow,project
gh extension install MarcJose/gh-repo-setup
```

`gh extension upgrade repo-setup` gets the newest version, and `--pin v0.1.0` at the installation
stays at one. On Windows, the GitHub CLI also needs [Git](https://git-scm.com) for it.

Look at the result first, then apply it:

```sh
gh repo-setup acme/demo --flow github-flow --dry-run
gh repo-setup acme/demo --flow github-flow
```

With `--create public` or `--create private`, it creates the repository as well.

[docs/usage.md](docs/usage.md) has the other options and the configuration file.

## Add a setting

This block in [src/gh_repo_setup/settings.toml](src/gh_repo_setup/settings.toml) is all it takes. The
setup, `--dry-run` and `--check` read the same entry:

```toml
[[setting]]
name = "Rebase merging"
set = { allow_rebase_merge = false }
```

## Documentation

- [docs/usage.md](docs/usage.md): options, configuration file, projects and exit codes
- [docs/architecture.md](docs/architecture.md): the parts of the program and how they work together
- [docs/releases.md](docs/releases.md): what a release contains and how to check it
- [CHANGELOG.md](CHANGELOG.md): what changed in each release
- [CONTRIBUTING.md](CONTRIBUTING.md): testing and submitting changes
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md): how to treat each other
- [SECURITY.md](SECURITY.md): reporting vulnerabilities privately

## License

MIT, see [LICENSE](LICENSE). The copyright of each file is in its header or in `REUSE.toml`.

gh-repo-setup is an independent project and not affiliated with GitHub.
