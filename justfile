set allow-duplicate-variables

# Shared recipes are imported flat and prefixed (md-fmt, md-fmt-check).
# import? tolerates the files being absent so `just fetch` works on a fresh clone.

import? '.just/remote/md.just'

import? '.just/remote/just.just'

# No documentation site, so md formats every markdown file in the repository.
md_site_dir := ""

# Everything in this repository is markdown somebody wrote, so only the skills
# are excluded from formatting: .claude, by the shared recipe, and .agents/skills,
# which links to .claude/skills for Codex.
md_extra_excludes := "--exclude '**/.agents/**'"

# --- Fetch ---

# List the recipes
default:
    @just --list

# Fetch shared justfiles from osapi-justfiles
#
# It clones the latest commit of main from github.com. The raw URL of a branch
# is cached for five minutes, so a run just after a merge got the old modules
# and said nothing (osapi-io/osapi-justfiles#108). raw.githubusercontent.com
# also answered 503 for more than a minute on 25 December 2026. A clone has
# neither problem. The commit goes to .just/remote/VERSION, so a build records
# what it used.
fetch:
    #!/usr/bin/env bash
    set -euo pipefail
    src=$(mktemp -d)
    trap 'rm -rf "$src"' EXIT
    for try in 1 2 3; do
        git clone -q --depth 1 https://github.com/osapi-io/osapi-justfiles "$src" && break
        [ "$try" = 3 ] && exit 1
        sleep 10
    done
    sha=$(git -C "$src" rev-parse HEAD)
    mkdir -p .just/remote
    for module in md just; do
        cp "$src/$module/$module.just" .just/remote/
    done
    echo "$sha" > .just/remote/VERSION
    echo "osapi-justfiles $sha"

# --- Top-level orchestration ---

# Run all checks
test:
    just md-fmt-check
    just just-fmt-check
    just check-docs

# --- Checks ---

# Check links, anchors, skill frontmatter and the documentation contract
check-docs:
    uv run --no-project --python 3.13 python scripts/check_docs.py

# Format and lint before committing
ready:
    just md-fmt
    just just-fmt
