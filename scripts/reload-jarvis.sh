#!/bin/zsh
# Reload both Jarvis apps so code changes go live immediately.
#   ./scripts/reload-jarvis.sh         # FAST: restart voice agent + relaunch Desktop
#                                      #   (picks up jarvis/*.py — backend is editable)
#   ./scripts/reload-jarvis.sh --build # FULL: also rebuild the Desktop frontend/bundle
#                                      #   (needed when desktop/src or src-tauri changed)
set -e
REPO="$HOME/Developer/jarvis"
UID_="$(id -u)"

if [[ "$1" == "--build" ]]; then
  echo "[reload] rebuilding Desktop app (frontend + bundle)…"
  cd "$REPO/desktop"
  npm run build >/dev/null 2>&1
  npm run tauri build >/dev/null 2>&1
  rm -rf "$HOME/Applications/Jarvis Desktop.app" "$HOME/Applications/Jarvis GUI.app"
  cp -R "src-tauri/target/release/bundle/macos/Jarvis.app" "$HOME/Applications/"
  echo "[reload] rebuilt + reinstalled."
fi

# 1) Voice agent — restart picks up jarvis/voice/*.py + jarvis/*.py changes
launchctl kickstart -k "gui/$UID_/com.jarvis.voice" >/dev/null 2>&1 && echo "[reload] voice agent restarted"

# 2) Desktop GUI — relaunch re-spawns the `jarvis serve` backend with latest code
if pgrep -f "Jarvis.app/Contents" >/dev/null 2>&1; then
  pkill -f "Jarvis.app/Contents" 2>/dev/null; pkill -f "jarvis serve" 2>/dev/null; sleep 1
  open "$HOME/Applications/Jarvis.app" && echo "[reload] Jarvis relaunched"
else
  echo "[reload] Jarvis not running (skipped); open it from the menu bar when needed"
fi
echo "[reload] done."
