#!/usr/bin/env bash
# Register the Omarchy bar plugin: copy the repo's plugin folder into the config,
# which is what the shell loads live.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$REPO/plugin/dev_ia.agent-cu"
DEST="$HOME/.config/omarchy/plugins/dev_ia.agent-cu"

echo "agent-cu omarchy plugin"
omarchy plugin validate "$SRC"
echo "  validate: ok"

mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST"
cp -r "$SRC" "$DEST"
echo "  installed: $DEST"

if omarchy plugin list --json 2>/dev/null | grep -q '"dev_ia.agent-cu"'; then
  echo "  discovered by the shell"
else
  echo "  note: the shell has not discovered it yet; it appears after a reload"
fi

cat <<'EOF'

  Next:
    omarchy plugin enable dev_ia.agent-cu right
    omarchy agent look plugin ~/.config/omarchy/plugins/dev_ia.agent-cu
EOF
