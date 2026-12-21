#!/usr/bin/env bash
# usage: mkrepo.sh <dir>  -> repo with main + worktree wt2 on branch feat having an unpushed commit, bare origin
set -e
d=$1; rm -rf "$d"; mkdir -p "$d"; cd "$d"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null HOME=$d/.h; mkdir -p $HOME
git init -q -b main repo; git init -q --bare origin.git
cd repo
git config user.email a@b; git config user.name t
echo a > a; git add a; git commit -qm c1
git remote add origin ../origin.git; git push -q origin main
git worktree add -q -b feat ../wt2
(cd ../wt2; git config user.email a@b; git config user.name t; echo f > f; git add f; git commit -qm feat1)
git branch lone; (cd /; true)
git checkout -q -b mine; echo m > m; git add m; git commit -qm mine1; git checkout -q main
echo ready
