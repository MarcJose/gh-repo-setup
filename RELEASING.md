# Releasing gh-repo-setup

This guide is for the maintainers. What a release contains, and how to check it, is in
[docs/releases.md](docs/releases.md). The commands here release version 1.2.0, as an example.

Releases need the public repository: only there does GitHub offer the build provenance.

## Before a release

`tools/update-pins.py --check` reports which container images of the workflows are behind; without
`--check`, it renews them. Dependabot does not see these.

`tools/dist.sh out/` makes the files of a release and publishes nothing. It needs `python-build` and
`python-hatchling`. The CI does the same for every pull request.

## Preparing the release

Commit messages follow Conventional Commits, as [CONTRIBUTING.md](CONTRIBUTING.md) describes, so
that the changelog and the next version can come from them. Run on `main`

```sh
tools/release.py            # or tools/release.py 1.2.0 to choose the version
```

It takes the next version from the commits since the last release (`git-cliff`) and commits on the
new branch `release/1.2.0`:

- the version in `src/gh_repo_setup/__init__.py`
- the version in the commands of `docs/releases.md` and in the example of the issue form, which a
  pre-release leaves at the latest release
- a section in `CHANGELOG.md`, made from the commits, or the date of a section that you wrote before

The section becomes the text of the release. Rewrite it for the people who use gh-repo-setup, and amend
the commit. `tools/release.py --check` tells whether all the files agree, and `tests/check.py` runs
it.

`main` takes changes through pull requests only, the release too:

```sh
git push origin release/1.2.0
gh pr create --base main --title 'chore(release): 1.2.0'
```

## Tagging the release

Once the checks pass and the pull request is merged:

```sh
git switch main && git pull
tools/release.py --finish 1.2.0
git push origin v1.2.0
```

`--finish` tags the merge on `main` once it matches `origin/main`, with the changelog section as the
message.

Pushing the tag starts `.github/workflows/release.yml`. It runs the CI and security checks, builds
the files twice on separate runners and compares them, and publishes everything with checksums,
signatures and build provenance. It publishes only after every other job passed. If one fails,
nothing is out yet: correct it on `main` and release the next version.
