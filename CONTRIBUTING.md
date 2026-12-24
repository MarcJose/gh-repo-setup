# Contributing to github-init

Thank you for helping. Bug reports, ideas and code are all welcome. Everyone taking part follows
the [Code of Conduct](CODE_OF_CONDUCT.md). Security problems go through
[SECURITY.md](SECURITY.md), not public issues.

## Issues

Bugs and ideas go into the [issues](https://github.com/MarcJose/github-init/issues/new/choose), each
with its form. For a larger change, open an Idea first, so that you can agree on the way before you
spend time on it.

## Setting up

github-init needs Python 3.11 or newer, and no build. This runs it from the source:

```sh
PYTHONPATH=src python3 -m github_init acme/demo --dry-run
```

The tests need nothing more. The other checks need some tools, on Arch Linux:

```sh
sudo pacman -S --needed git-cliff ruff vale reuse
sudo pacman -S --needed gitleaks actionlint shellcheck zizmor
```

Turn on the Git hooks once, so that the checks run before each commit and push:

```sh
git config core.hooksPath .githooks
```

## Adding a setting

A repository setting is a `[[setting]]` block in `src/github_init/settings.toml`, and a board a block
in `src/github_init/boards.toml`. The top of each file explains the entries. The names of the fields
are in the [documentation of GitHub](https://docs.github.com/en/rest/repos/repos#update-a-repository).
The setup and the check use the entry without more code, and the tests cover it. In the same way, add

- a ruleset or a rule to `rulesets.toml`
- a security feature to `features.toml`
- a label to `labels.toml`, or an environment to `environments.toml`
- a file for repositories to `templates/`, and to `templates.toml` if it needs a condition

A new version of an action goes into the workflows of this repository and into those of `templates/`.
A test compares both.

Try it with `--dry-run` on a repository of your own.

## Making a change

- **Tests.** New behavior gets a test. Tests use no network: a repository in memory stands in for
  GitHub.
- **Options.** A new or changed option goes into `src/github_init/config.py`, `src/github_init/cli.py`
  and `docs/usage.md`. A test checks that every entry of the configuration file has an option.
- **Code.** Code, comments and commit messages are in English. Comments say why, not what. Vale
  checks the English against the Google developer documentation style, with the exceptions in
  `.vale.ini`. Words of the project that it does not know go into
  `.vale/styles/config/vocabularies/GithubInit/accept.txt`.
- **Layout.** [docs/architecture.md](docs/architecture.md) describes the files and how they work
  together.
- **License headers.** Every file names its copyright and license, in its first lines or in
  `REUSE.toml`.
- **Dependencies.** The program has none, and that should stay so.

## The checks

```sh
tests/check.py             # everything below but security
tests/check.py --tests     # the unit tests, which need only Python
tests/check.py --texts     # lints, version, license headers and prose
tools/security.py          # secrets, workflows, shell scripts
tools/update-pins.py       # renews the container images pinned in the workflows
```

`tools/security.py` skips tools that are not installed and names them at the end.

With the Git hooks turned on, the quick checks run before a commit: secrets in the staged changes,
the unit tests and the license headers. Before a push, `tests/check.py` and `tools/security.py` run
in full. The CI runs all of them for every pull request, the unit tests on Linux, Windows and macOS.

## Commits and pull requests

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org):

```
type(scope): what the change does, in the present tense

Why it is needed, and what a reviewer should know.
```

The types are `feat`, `fix`, `perf`, `refactor`, `docs`, `test`, `build`, `ci`, `chore`, `style`
and `revert`. The scope is optional, such as `cli` or `projects`. A `!` after the type or scope marks
a change that breaks the options or the configuration file. The subject has at most 100
characters. The title of a pull request follows the same form.

Branch off `main` and open the pull request against it. Start the name of the branch with
`feature/`, `fix/`, `hotfix/`, `perf/`, `refactor/`, `docs/`, `test/`, `build/`, `ci/` or `chore/`,
in lower case, such as `fix/short-name`. Sign off every commit with `git commit -s`, which
certifies the [Developer Certificate of Origin](https://developercertificate.org), and sign it
with your key. A workflow checks the title, the branch and the commits.

[RELEASING.md](RELEASING.md) describes how the maintainers make a release.

Describe a change that users notice in `CHANGELOG.md`, in the section of the next release.

## License

github-init is under the [MIT license](LICENSE). By contributing, you agree to publish your
contribution under it.
