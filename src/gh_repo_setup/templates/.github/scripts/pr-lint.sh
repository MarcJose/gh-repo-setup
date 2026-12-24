#!/usr/bin/env bash
#
# Pull request checks, run by .github/workflows/pr-lint.yml as a required status check:
#   - the PR title and every commit follow Conventional Commits
#   - the branch name follows the naming convention
#   - every commit is signed off (git commit -s)
#
# Inputs (environment): PR_TITLE, HEAD_REF, BASE_REF, BASE_SHA, HEAD_SHA
set -euo pipefail

BRANCH_PATTERN='^((feature|fix|hotfix|chore|docs|refactor|test|ci|build|perf)/[a-z0-9._-]+(/[a-z0-9._-]+)*|release/v?[0-9]+\.[0-9]+(\.[0-9]+)?(-[0-9a-z.-]+)?|dependabot/.+)$'
COMMIT_PATTERN='^((feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([A-Za-z0-9._/-]+\))?!?: .+|Merge .+|Revert ".+")'

errors=0
error() { printf '::error::%s\n' "$*"; errors=$((errors + 1)); }
pass()  { printf 'ok: %s\n' "$*"; }

if [[ $PR_TITLE =~ $COMMIT_PATTERN ]]; then
  pass "PR title"
else
  error "The PR title must follow Conventional Commits, such as 'feat(api): add login'."
fi

if [[ $HEAD_REF =~ $BRANCH_PATTERN ]]; then
  pass "branch name '$HEAD_REF'"
#@if GIT_FLOW
elif [[ $HEAD_REF == develop || ( $HEAD_REF == main && $BASE_REF == develop ) ]]; then
  pass "branch '$HEAD_REF' into '$BASE_REF'"
#@end
else
  error "Branch name '$HEAD_REF' does not match the naming convention (for example feature/123-short-name, fix/…, release/1.2.0)."
fi
#@if GIT_FLOW

if [[ $BASE_REF == main && ! $HEAD_REF =~ ^(develop|release/.+|hotfix/.+|dependabot/.+)$ ]]; then
  error "Only develop, release/ and hotfix/ branches go into main. Open the pull request against develop."
fi
#@end

before=$errors
while read -r sha; do
  [[ -n $sha ]] || continue
  subject=$(git log -1 --format=%s "$sha")
  if [[ ! $subject =~ $COMMIT_PATTERN ]]; then
    error "Commit ${sha:0:7} '$subject' does not follow Conventional Commits."
  fi
  if [[ $(git log -1 --format=%an "$sha") != *"[bot]" ]] \
     && ! grep -q '^Signed-off-by: ' <<< "$(git log -1 --format=%B "$sha")"; then
    error "Commit ${sha:0:7} is not signed off (git commit -s)."
  fi
done < <(git rev-list --no-merges "$BASE_SHA..$HEAD_SHA")
if ((errors == before)); then pass "commit messages and sign-off"; fi

exit $((errors > 0))
