#!/usr/bin/env bash
set -euo pipefail

# Named volumes keep the owner they were created with; re-own any that aren't ours.
for dir in /workspace/.venv ~/.cache/uv ~/.local/share/uv/python ~/.config/gh ~/.claude ~/.codex; do
  if [ -d "$dir" ] && [ "$(stat -c %u "$dir")" != "$(id -u)" ]; then
    sudo chown -R "$(id -u):$(id -g)" "$dir"
  fi
done

# Personal agent config: ~/.agents is bind-mounted from the host.
link() { # link <target> <path>
  local target=$1 path=$2
  if [ -e "$path" ] && [ ! -L "$path" ]; then
    mv "$path" "$path.bak.$(date +%s)"
  fi
  ln -sfn "$target" "$path"
}
mkdir -p ~/.agents/skills ~/.agents/claude/agents
link ~/.agents/AGENTS.md     ~/.claude/CLAUDE.md
link ~/.agents/skills        ~/.claude/skills
link ~/.agents/claude/agents ~/.claude/agents
link ~/.agents/AGENTS.md     ~/.codex/AGENTS.md

# Project environment (dev group: Home Assistant, pytest-homeassistant, ruff).
uv sync
