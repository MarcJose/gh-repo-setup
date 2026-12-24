# Releases

This page describes what a [release](https://github.com/MarcJose/github-init/releases) of github-init
contains, with version 0.1.0 as the example. Versions follow
[Semantic Versioning](https://semver.org). How a release is made is in
[RELEASING.md](../RELEASING.md).

| File | What it is |
|---|---|
| `github_init-X.Y.Z-py3-none-any.whl` | the program, for every system with Python |
| `github_init-X.Y.Z.tar.gz` | its source |
| `SHA256SUMS`, `SHA512SUMS` | checksums of these files |
| `*.sigstore.json` | the Sigstore signatures of the checksums |
| `github_init-X.Y.Z.intoto.jsonl` | the build provenance |

## Installing a download

```sh
pipx install ./github_init-0.1.0-py3-none-any.whl
```

## Checking a download

Sigstore signs the checksums without a key. The signature names the workflow and the tag that made
them. With [cosign](https://docs.sigstore.dev/cosign/), check the signature, then the files:

```sh
cosign verify-blob SHA256SUMS --bundle SHA256SUMS.sigstore.json \
    --certificate-oidc-issuer https://token.actions.githubusercontent.com \
    --certificate-identity-regexp '^https://github.com/MarcJose/github-init/\.github/workflows/release\.yml@refs/tags/v'
sha256sum --check --ignore-missing SHA256SUMS
```

The GitHub CLI checks where and from which commit a file was built. With `--bundle`, it takes the
provenance from the release instead of asking GitHub for it:

```sh
gh attestation verify github_init-0.1.0.tar.gz --repo MarcJose/github-init \
    --bundle github_init-0.1.0.intoto.jsonl
```

## Rebuilding the files

The files are reproducible. With the same versions of Python and hatchling, `tools/dist.sh out/` in a
checkout of the tag gives the same bytes. The release workflow checks that with two builds on
separate runners before it publishes.
