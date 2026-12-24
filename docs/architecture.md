# Architecture

gh-repo-setup is one Python package that needs nothing but the standard library. What it sets up is
described in TOML files, and the code compares that with GitHub.

## The way through the program

1. `main` in `cli.py` reads the options, and `load_config` in `config.py` puts them on top of the
   configuration file and checks them.
2. `make_plan` in `plan.py` reads the repository and compares it with the desired state. The result
   is a list of items: the ones that are fine, and the ones that know how to apply their change.
   Each area has a function for its items. If a project is wanted, `Board` in `projects.py` adds more.
3. If the repository does not exist, `new.py` answers in place of GitHub, as a new repository would.
   That plan is what `--dry-run` shows. Otherwise the repository is created, and planned again.
4. `run` in `cli.py` goes through the list. `--check` and `--dry-run` print it, and otherwise each
   change is applied. If one fails, the others still run.
5. At the end come the steps to do by hand.

## The files

| File in `src/gh_repo_setup/` | Holds |
|---|---|
| `settings.toml` | the repository settings, for both flows |
| `rulesets.toml` | the protection of branches and tags |
| `features.toml` | security features and the rules for GitHub Actions |
| `labels.toml`, `environments.toml` | labels and environments |
| `templates.toml` | when a template applies, and what takes its place |
| `templates/` | the files for repositories |
| `boards.toml` | the boards, their fields and views |
| `boards/` | the README files of the projects |
| `cli.py` | the options and the output |
| `config.py` | the configuration file and its checks |
| `plan.py` | the whole plan, with branches and settings |
| `files.py` | filling in the templates, and the pull request |
| `rulesets.py` | rulesets and their comparison |
| `features.py` | what `features.toml` describes |
| `access.py` | labels, teams and environments |
| `new.py` | creating a repository |
| `items.py` | the parts of a plan, and helpers |
| `projects.py` | GitHub Projects |
| `github.py` | the calls of the GitHub CLI |

## Decisions

- **One entry for setting and checking.** A setting that is applied but not checked cannot happen, as
  both read the same line.
- **Nothing is written while planning.** The plan is complete before the first change. Only a new
  repository is created before its final plan.
- **Only stricter.** For rulesets, the stricter value wins, so that a run never weakens a repository.
- **`develop` comes first.** Deleting branches after a merge is turned on only after asking GitHub
  whether a ruleset protects `develop`.
- **The answer counts.** GitHub silently ignores fields it does not support. After each change, the
  answer is therefore compared with the desired values.
- **The GitHub CLI does the login.** gh-repo-setup never sees a token, and works with every host that
  `gh` knows.
- **No further packages.** The program is small, and each package would be one more to trust.
