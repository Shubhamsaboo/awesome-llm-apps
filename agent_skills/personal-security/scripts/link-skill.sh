#!/usr/bin/env sh
# Symlink this repository root (the skill directory) into agent skill directories.
# Usage:
#   scripts/link-skill.sh                 # link detected agent dirs under $HOME
#   scripts/link-skill.sh DIR [DIR ...]   # link into DIR/personal-security
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
NAME=$(basename "$ROOT")

if [ "$NAME" != "personal-security" ]; then
  echo "warning: repo folder is '$NAME'; skill name must be 'personal-security'" >&2
fi

link_into() {
  skill_dir=$1
  [ -n "$skill_dir" ] || return 0
  mkdir -p "$skill_dir"
  target="$skill_dir/$NAME"
  if [ -L "$target" ]; then
    current=$(readlink "$target" || true)
    if [ "$current" = "$ROOT" ]; then
      echo "already linked: $target -> $ROOT"
      return 0
    fi
    echo "replacing symlink: $target (was $current)" >&2
    rm "$target"
  elif [ -e "$target" ]; then
    echo "refusing to replace non-symlink: $target" >&2
    return 1
  fi
  ln -s "$ROOT" "$target"
  echo "linked: $target -> $ROOT"
}

if [ "$#" -gt 0 ]; then
  for dir in "$@"; do
    link_into "$dir"
  done
  exit 0
fi

linked=0
for root in "$HOME/.hermes" "$HOME/.claude" "$HOME/.codex" "$HOME/.config/opencode"; do
  if [ -d "$root" ]; then
    link_into "$root/skills"
    linked=$((linked + 1))
  fi
done
if [ "$linked" -eq 0 ]; then
  echo "no agent directory detected; pass paths explicitly, e.g.:" >&2
  echo "  $0 ~/.hermes/skills ~/.claude/skills" >&2
  exit 1
fi
