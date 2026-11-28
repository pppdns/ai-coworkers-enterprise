#!/usr/bin/env bash
# SessionStart: bring local `main`, and a fresh worktree, up to date with origin/main.
# Desktop-app worktrees branch from the local origin/main ref, which may be stale.
# Only ever fast-forwards: never merges, rebases or resets. Prints one line per change.
source "$(dirname "$0")/common.sh"
cd "$(checkout_root)" || exit 0
GIT_TERMINAL_PROMPT=0 git fetch --quiet origin 2>/dev/null || exit 0   # offline, no remote or no credentials: nothing to do
remote=origin/main
git rev-parse -q --verify "$remote" >/dev/null || exit 0

# Local main: fast-forward only if it has no commits of its own and its checkout is clean.
if git rev-parse -q --verify refs/heads/main >/dev/null \
  && [ "$(git rev-parse main)" != "$(git rev-parse "$remote")" ] \
  && git merge-base --is-ancestor main "$remote"; then
  old="$(git rev-parse main)"
  main_wt="$(git worktree list --porcelain | awk '/^worktree /{wt=substr($0,10)} /^branch refs\/heads\/main$/{print wt; exit}')"
  if [ -n "$main_wt" ]; then
    [ -z "$(git -C "$main_wt" status --porcelain --untracked-files=no)" ] \
      && git -C "$main_wt" merge --ff-only --quiet "$remote" >/dev/null 2>&1
  else
    git update-ref refs/heads/main "$(git rev-parse "$remote")" "$old"
  fi
  [ "$(git rev-parse main)" != "$old" ] \
    && echo "Fast-forwarded local main to $remote ($(git rev-list --count "$old..main") new commits)."
fi

# A fresh linked worktree: on a branch other than main, not pushed yet, clean, no commits of its own.
branch="$(git symbolic-ref -q --short HEAD)" || exit 0
[ "$branch" != main ] || exit 0
[ "$(git rev-parse --absolute-git-dir)" != "$(git rev-parse --path-format=absolute --git-common-dir)" ] || exit 0
git rev-parse -q --verify '@{u}' >/dev/null 2>&1 && exit 0
[ -z "$(git status --porcelain)" ] || exit 0
head="$(git rev-parse HEAD)"
[ "$head" != "$(git rev-parse "$remote")" ] || exit 0
git merge-base --is-ancestor HEAD "$remote" || exit 0
git merge --ff-only --quiet "$remote" >/dev/null 2>&1 \
  && echo "Fast-forwarded this new worktree to $remote ($(git rev-list --count "$head..HEAD") new commits)."
exit 0
