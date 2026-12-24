# Releases

This page describes what a [release](https://github.com/MarcJose/gh-repo-setup/releases) of gh-repo-setup
contains, with version 0.1.0 as the example. Versions follow
[Semantic Versioning](https://semver.org). How a release is made is in
[RELEASING.md](../RELEASING.md).

| File | What it is |
|---|---|
| `gh_repo_setup-X.Y.Z-py3-none-any.whl` | the program, for every system with Python |
| `gh_repo_setup-X.Y.Z.tar.gz` | its source |
| `SHA256SUMS`, `SHA512SUMS` | checksums of these files |
| `*.sigstore.json` | the Sigstore signatures of the checksums |
| `gh_repo_setup-X.Y.Z.intoto.jsonl` | the build provenance |

## Installing a download

```sh
pipx install ./gh_repo_setup-0.1.0-py3-none-any.whl
```

The program is then called `gh-repo-setup`. As an extension of the GitHub CLI, it needs no download:
`gh extension install MarcJose/gh-repo-setup --pin v0.1.0`.

## Checking a download

Sigstore signs the checksums without a key. The signature names the workflow and the tag that made
them. With [cosign](https://docs.sigstore.dev/cosign/), check the signature, then the files:

```sh
cosign verify-blob SHA256SUMS --bundle SHA256SUMS.sigstore.json \
    --certificate-oidc-issuer https://token.actions.githubusercontent.com \
    --certificate-identity-regexp '^https://github.com/MarcJose/gh-repo-setup/\.github/workflows/release\.yml@refs/tags/v'
sha256sum --check --ignore-missing SHA256SUMS
```

The GitHub CLI checks where and from which commit a file was built. With `--bundle`, it takes the
provenance from the release instead of asking GitHub for it:

```sh
gh attestation verify gh_repo_setup-0.1.0.tar.gz --repo MarcJose/gh-repo-setup \
    --bundle gh_repo_setup-0.1.0.intoto.jsonl
```

## Rebuilding the files

The files are reproducible. With the same versions of Python and hatchling, `tools/dist.sh out/` in a
checkout of the tag gives the same bytes. The release workflow checks that with two builds on
separate runners before it publishes.
