#!/bin/zsh
# Install the "Organize Book" Finder Quick Action.
#
# 1. Syncs this project's virtualenv (the Quick Action runs .venv/bin/book-dir-org)
#    and builds the SwiftUI status panel into .build/book-status-panel.
# 2. Copies quick-action/Organize Book.workflow into ~/Library/Services,
#    pointing it at this checkout (so the project can live anywhere).
# 3. Refreshes the Services menu.
set -euo pipefail

project_dir=${0:A:h}
workflow_name="Organize Book.workflow"
target=~/Library/Services/$workflow_name

uv_bin=${commands[uv]:-/opt/homebrew/bin/uv}
"$uv_bin" sync --project "$project_dir" --quiet

# Build the native status card shown when a book is organized. If the build
# fails (e.g. no Xcode command-line tools), the Quick Action falls back to a
# plain text notification.
mkdir -p "$project_dir/.build"
if xcrun swiftc -O -parse-as-library \
    -o "$project_dir/.build/book-status-panel" \
    "$project_dir/panel/BookStatusPanel.swift"; then
    print "Built status panel helper"
else
    print -u2 "Warning: couldn't build the status panel; text notifications will be used instead."
fi

rm -rf -- "$target"
cp -R "$project_dir/quick-action/$workflow_name" "$target"

# The Run Shell Script action calls the CLI by absolute path because
# Automator runs with a minimal PATH.
command_string="\"$project_dir/.venv/bin/book-dir-org\" \"\$@\""
plutil -replace actions.0.action.ActionParameters.COMMAND_STRING -string "$command_string" \
    "$target/Contents/document.wflow"

# A workflow copied in by hand (rather than saved from Automator) is registered
# but not switched on for Finder's Quick Actions menu. Enable it the way
# Automator would, in the pbs NSServicesStatus preferences. `defaults write`
# can't parse the key, so round-trip the domain through plistlib.
pbs_tmp=$(mktemp -t pbs)
defaults export pbs "$pbs_tmp"
"$project_dir/.venv/bin/python" - "$pbs_tmp" <<'EOF'
import plistlib
import sys

path = sys.argv[1]
with open(path, "rb") as handle:
    prefs = plistlib.load(handle)
modes = {"ContextMenu": True, "FinderPreview": True, "ServicesMenu": True, "TouchBar": True}
prefs.setdefault("NSServicesStatus", {})["(null) - Organize Book - runWorkflowAsService"] = {
    "presentation_modes": modes
}
with open(path, "wb") as handle:
    plistlib.dump(prefs, handle)
EOF
defaults import pbs "$pbs_tmp"
rm -f -- "$pbs_tmp"

/System/Library/CoreServices/pbs -flush
/System/Library/CoreServices/pbs -update
print "Installed $target"
print "Right-click a file or folder in Finder → Quick Actions → Organize Book"
