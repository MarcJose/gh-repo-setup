# Security

gh-repo-setup changes the settings of repositories with the rights of the person who runs it. Reports of
flaws are welcome, and each one gets serious attention.

## Reporting a vulnerability

Please report it privately, not in a public issue or pull request:

- through GitHub, under
  [Security → Report a vulnerability](https://github.com/MarcJose/gh-repo-setup/security/advisories/new),
  the preferred way, or
- by mail to Marc Jose, [marc@hahn-jose.de](mailto:marc@hahn-jose.de).

Helpful are the version (`gh repo-setup --version`), the steps that show the problem, and what an
attacker gains by it. A rough report is better than none.

You can expect an answer within a week. Once the problem is clear, a new release fixes it, and a
GitHub security advisory describes it. Unless you prefer otherwise, the advisory and the changelog
name you. Please keep the details private until the release is out. If a fix takes longer than 90
days, you and the maintainer agree on a date together.

## Supported versions

Fixes go into the newest release only.

## What counts

Among others:

- `--check` or `--dry-run` changing something.
- gh-repo-setup changing another repository or project than the one it names.
- A setting that ends up less strict than the output says.
- An answer of GitHub, or a name in it, that makes gh-repo-setup run something.
- A release that someone can replace without its checksums or signatures showing it.

A flaw in the GitHub CLI or in GitHub belongs to [GitHub](https://bounty.github.com).

## What gh-repo-setup does

- It talks to GitHub through `gh` only, and never sees your token.
- It sends no data to anyone else.
- It never lowers the protection that a ruleset has.
- It reads `gh-repo-setup.toml` in the current directory and writes no files.
- It has no dependencies besides Python and `gh`.
