# Using gh-repo-setup

`gh repo-setup --help` lists every option. This page shows how they work together.

## Examples

```sh
# What would change for GitHub flow
gh repo-setup acme/demo --dry-run

# Set up Git flow
gh repo-setup acme/demo --flow git-flow

# Check it later with the same options
gh repo-setup acme/demo --flow git-flow --check

# Create a public repository with everything in it
gh repo-setup acme/demo --create public --license MIT --description 'Shows how it works'

# With a Scrum board
gh repo-setup acme/demo --project scrum
```

You need admin rights on the repository. If it exists, it has to have a branch `main`. If it does
not, `--create` creates it.

## What it sets up

| Area | |
|---|---|
| `files` | documents, issue forms, and workflows, where the repository has none of its own |
| `branches` | the branches of the flow |
| `rulesets` | protection of these branches and of the release tags, with the required checks |
| `settings` | the ways to merge, and more |
| `security` | Dependabot, secret and code scanning, and what GitHub Actions may do |
| `labels` | those of the issue forms, and a few more |
| `teams` | access of the teams in the configuration file |
| `environments` | `release`, for tags that start with `v` |

`--skip` leaves out an area, one of the files, or a line of the output by its name:

```sh
gh repo-setup acme/demo --skip labels --skip AGENTS.md --skip 'Ruleset protect-main'
```

By default, the wiki is off, and the Projects tab as well, unless you create a project. Commits in the
browser need a sign-off, and workflows from forks of others wait for your approval. Discussions,
topics, the homepage and the retention of logs stay as they are unless the configuration has them.

### Malware alerts

The API can neither turn on the malware alerts of Dependabot nor tell whether they are on. The end of
the output has the link to do it by hand. Once it is done, `--skip 'Dependabot malware alerts'` or an
entry in the configuration file ends the reminder.

### Signed commits

The protected branches take signed commits only. A pull request with an unsigned commit cannot be
merged, not even by an admin unless `admin_bypass` is on. Everyone who contributes needs a key for
signing. To do without, set
`signed_commits = false`. A ruleset that requires signatures already keeps doing so.

### What stays

What you have stays. A ruleset only gets stricter and keeps its exceptions, and labels, teams and
reviewers are only added.

### Files

A new repository gets the files right away. In another one, gh-repo-setup opens a pull request from the
branch `chore/gh-repo-setup`. It leaves out what the repository has already, under the same or a similar
name, such as `docs/contributing.rst` or `renovate.json`.

The checks of the workflows become required once the workflows are in the repository. Run gh-repo-setup
again after merging the pull request. Requiring them earlier would block every other pull request.

If GitHub refuses the workflows, the login lacks the right for them: `gh auth refresh -s workflow`.

Files that are there stay as they are, with one exception: after a change of the flow, the pull
request also updates those that came from gh-repo-setup and that nobody changed. For the others, the
end of the output names the lines to adapt.

### What GitHub does not offer everywhere

Such lines begin with `open` and give the reason. In private repositories on a free plan, there are
no rulesets, so nothing protects the branches. Secret and code scanning, private reports of
vulnerabilities, and the approval of releases are set up for public repositories only.

## Flows

`github-flow` is the default. Every change comes from a branch and goes into `main`, which is always
ready for a release:

```mermaid
%%{init: {"gitGraph": {"showCommitLabel": false}, "themeVariables": {
    "git0": "#0969da", "gitBranchLabel0": "#ffffff",
    "git1": "#8250df", "gitBranchLabel1": "#ffffff",
    "git2": "#cf222e", "gitBranchLabel2": "#ffffff"
}}}%%
gitGraph
    commit
    branch feature/search
    commit
    commit
    checkout main
    merge feature/search
    branch fix/umlauts
    commit
    checkout main
    merge fix/umlauts tag: "v1.1.0"
```

`git-flow` collects the changes for the next release in `develop`, and `main` has only what is
released. After a release or an urgent fix, `main` goes back into `develop`:

```mermaid
%%{init: {"gitGraph": {"showCommitLabel": false}, "themeVariables": {
    "git0": "#0969da", "gitBranchLabel0": "#ffffff",
    "git1": "#cf222e", "gitBranchLabel1": "#ffffff",
    "git2": "#9a6700", "gitBranchLabel2": "#ffffff",
    "git3": "#1a7f37", "gitBranchLabel3": "#ffffff",
    "git4": "#8250df", "gitBranchLabel4": "#ffffff"
}}}%%
gitGraph
    commit tag: "v1.0.0"
    branch develop order: 3
    commit
    branch feature/search order: 4
    commit
    commit
    checkout develop
    merge feature/search
    branch release/1.1.0 order: 2
    commit
    checkout main
    merge release/1.1.0 tag: "v1.1.0"
    checkout develop
    merge main
    checkout main
    branch hotfix/1.1.1 order: 1
    commit
    checkout main
    merge hotfix/1.1.1 tag: "v1.1.1"
    checkout develop
    merge main
```

| | `github-flow` | `git-flow` |
|---|---|---|
| Branches | `main` | `main` and `develop` |
| Merging into `main` | merge commits | merge commits |
| Merging into `develop` | | merge commits and squash |
| Fits | one version that is always current | planned releases |

To squash with GitHub flow instead, set `allow_merge_commit = false` in the
[configuration file](#configuration-file). To have the choice, skip
`'Ruleset main-merge-commits-only'`. With Git flow, keep merge commits, as `main` and `develop` would
drift apart without them.

With Git flow, branches are deleted after a merge only if a ruleset protects `develop` from
deletion. Otherwise, merging `develop` into `main` would delete it.

## Options

Every entry of the [configuration file](#configuration-file) has an option:

| Option | Entry | |
|---|---|---|
| `--flow` | `flow` | `github-flow` or `git-flow` |
| `--profile` | `profile` | `default`, or `compliance` for stricter settings |
| `--host` | `host` | another GitHub host, `github.com` by default |
| `--skip` | `skip` | leave something out, as [described](#what-it-sets-up) |
| `--create` | `create` | create the repository if it does not exist: `private`, `public` or `internal` |
| `--description` | `description` | what the repository is, for a new one |
| `--license` | `license` | add this license, such as `MIT` or `Apache-2.0` |
| `--contact` | `contact` | for `SECURITY.md` and the Code of Conduct |
| `--topic` | `topics` | add a topic |
| `--set has_wiki=true` | `[settings]` | a repository setting, by its name in the API of GitHub |
| `--team developers=push` | `[teams]` | access of a team |
| `--reviews` | `reviews` | approvals for a pull request |
| `--signed-commits`, `--no-signed-commits` | `signed_commits` | take signed commits only, the default |
| `--admin-bypass`, `--no-admin-bypass` | `admin_bypass` | let admins merge against the rules |
| `--require-check` | `checks` | require one more check |
| `--retention-days` | `retention_days` | how long to keep logs and artifacts |
| `--releases`, `--no-releases` | `releases` | changelog, release workflow and environment |
| `--reviewer` | `reviewers` | who approves releases |
| `--project` | `type` in `[project]` | create a GitHub Project: `kanban` or `scrum` |
| `--project-title`, `--project-weeks`, `--project-count`, `--project-start` | `title`, `weeks`, `count`, `start` | its title and iterations |

These are only on the command line:

| Option | |
|---|---|
| `--config` | another configuration file |
| `--dry-run` | show what would change |
| `--check` | report what differs, for example in a CI |

Repeat `--skip`, `--topic`, `--set`, `--team`, `--require-check` and `--reviewer` for more than one.

The profile `compliance` requires a review for every pull request, takes pull requests from
collaborators only, and turns off forks of private repositories in organizations.

## Configuration file

gh-repo-setup reads `gh-repo-setup.toml` in the current directory if there is one. An option on the
command line replaces the entry in the file. Only `--set` and `--team` are added to those of the file.

```toml
repository = "acme/demo"
flow = "github-flow"
profile = "compliance"

create = "private"
description = "Shows how it works"
license = "MIT"
contact = "security@example.com"      # for SECURITY.md and the Code of Conduct
releases = true                       # changelog, release workflow and environment
reviews = 1                           # approvals for a pull request
signed_commits = true                 # the default
admin_bypass = false                  # may admins merge a pull request against the rules?
checks = ["build", "CodeQL"]          # more checks to require, by their names
topics = ["github", "cli"]
retention_days = 90                   # of logs and artifacts
reviewers = ["octocat", "acme/leads"] # who approves releases; the owner by default
skip = ["labels"]

[teams]                               # pull, triage, push, maintain or admin
developers = "push"

[settings]          # your own values, by their names in the API of GitHub
has_wiki = true
has_discussions = true
homepage = "https://example.com"
is_template = false
allow_auto_merge = true

[project]
type = "scrum"
title = "Payments"
weeks = 1           # length of an iteration
count = 10          # iterations to create in advance
start = 2027-01-04  # the Monday of this week by default
```

A mistake in the file, such as an unknown name, stops gh-repo-setup before it changes anything.

## Projects

| Type | Iterations | Views |
|---|---|---|
| `kanban` | none | Backlog, Board, `My work` |
| `scrum` | 6 sprints of 2 weeks | Backlog, Sprint planning, Sprint board, Roadmap, `My work` |

An open project with the same title is used again, so several repositories can share a board. Its
columns, fields and views stay as they are, and only missing ones are added.

The first sprint starts on the Monday of this week, so that the board shows something right away. For
another day, use `--project-start`.

The API does not offer everything. The end of the output names what is left to do by hand, with the
link and what to click.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | done, or nothing differs |
| 1 | stopped with an error |
| 2 | some changes failed, the others are done |
| 3 | `--check` found differences |
