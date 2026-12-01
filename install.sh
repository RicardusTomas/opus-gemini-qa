#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SRC="${REPO_ROOT}/skills/opus-gemini-qa"

INSTALL_CLAUDE=1
INSTALL_AGY=1

for arg in "$@"; do
  case "$arg" in
    --claude-only) INSTALL_AGY=0 ;;
    --antigravity-only) INSTALL_CLAUDE=0 ;;
  esac
done

if [ "$INSTALL_CLAUDE" -eq 1 ]; then
  CLAUDE_DEST="${HOME}/.claude/skills/opus-gemini-qa"
  mkdir -p "$(dirname "$CLAUDE_DEST")"
  rm -rf "$CLAUDE_DEST"
  cp -R "$SKILL_SRC" "$CLAUDE_DEST"
  chmod +x "${CLAUDE_DEST}/scripts/run_executor.py"
  echo "[OK] Skill instalada para Claude Code em: ${CLAUDE_DEST}"
fi

if [ "$INSTALL_AGY" -eq 1 ]; then
  AGY_DEST="${HOME}/.gemini/config/plugins/opus-gemini-qa"
  mkdir -p "$(dirname "$AGY_DEST")"
  rm -rf "$AGY_DEST"
  mkdir -p "$AGY_DEST"
  cp "${REPO_ROOT}/plugin.json" "${AGY_DEST}/"
  cp "${REPO_ROOT}/README.md" "${AGY_DEST}/"
  cp -R "${REPO_ROOT}/skills" "${AGY_DEST}/"
  chmod +x "${AGY_DEST}/skills/opus-gemini-qa/scripts/run_executor.py"
  echo "[OK] Plugin instalado para Antigravity em: ${AGY_DEST}"
fi

echo ""
echo "Proximo passo: valide o ambiente executando:"
echo "  python3 \"${SKILL_SRC}/scripts/run_executor.py\" doctor"
