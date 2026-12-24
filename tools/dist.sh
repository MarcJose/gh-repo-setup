#!/bin/sh
# SPDX-FileCopyrightText: 2026 Marc Jose <marc@hahn-jose.de>
# SPDX-License-Identifier: MIT
# Makes the files of a release, the source and the wheel; the CI and the release workflow call it.
#
#   tools/dist.sh OUTDIR
#
# Needs python-build and python-hatchling. The files are reproducible: everything in them has the
# time of the last commit.
set -eu

[ $# = 1 ] || { echo "usage: tools/dist.sh OUTDIR" >&2; exit 2; }
out=$(mkdir -p "$1" && cd "$1" && pwd)
cd "$(dirname "$0")/.."
SOURCE_DATE_EPOCH=$(git log -1 --format=%ct)
export SOURCE_DATE_EPOCH
# The mode of the files goes into the archives.
umask 022
python3 -m build --no-isolation --outdir "$out" .
