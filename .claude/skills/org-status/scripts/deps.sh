#!/usr/bin/env bash
# Print every dependency a repository locks, one "ecosystem name version" per
# line, read from a git ref rather than the working tree so a local branch
# cannot hide what the default branch ships.
#
#   deps.sh <clone> [ref]      ref defaults to origin/HEAD
#
# Covers go.sum (Go), bun.lock and package-lock.json (npm), and uv.lock
# (PyPI, registry packages only). A lockfile kind this does not parse is
# printed to stderr as "unparsed <path>", because a lockfile nobody scanned
# must not read as a clean one.
set -euo pipefail
dir=$1 ref=${2:-origin/HEAD}
cd "$dir"
git ls-tree -r --name-only "$ref" | grep -v node_modules | while read -r f; do
  case "$f" in
    go.sum | */go.sum)
      git show "$ref:$f" | awk '{v=$2; sub(/\/go\.mod$/, "", v); print "Go", $1, v}' ;;
    bun.lock | */bun.lock)
      git show "$ref:$f" |
        sed -nE 's/^[[:space:]]+"[^"]+": \["(@?[^@"]+)@([^"]+)".*/npm \1 \2/p' |
        grep -vE ' (workspace|file|link|github|git\+[^ ]*):' || true ;;
    package-lock.json | */package-lock.json)
      git show "$ref:$f" | jq -r '.packages // {} | to_entries[] | select(.key != "" and .value.version) |
        "npm \(.key | sub(".*node_modules/"; "")) \(.value.version)"' ;;
    uv.lock | */uv.lock)
      # A package from a git URL, a path or the project itself is not on PyPI.
      # A package from another registry is not scanned, so the file is named.
      git show "$ref:$f" | awk -v f="$f" '/^\[\[package\]\]/ {n = v = ""} /^name = / {n = $3} /^version = / {v = $3}
        /^source = \{ registry = "https:\/\/pypi\.org\/simple" \}/ && n != "" {gsub(/"/, "", n); gsub(/"/, "", v); print "PyPI", n, v; next}
        /^source = \{ registry = / {other = 1}
        END {if (other) print "unparsed " f " (a registry other than pypi.org)" > "/dev/stderr"}' ;;
    bun.lockb | */bun.lockb | yarn.lock | */yarn.lock | pnpm-lock.yaml | */pnpm-lock.yaml | Cargo.lock | */Cargo.lock)
      echo "unparsed $f" >&2 ;;
  esac
done | sort -u
