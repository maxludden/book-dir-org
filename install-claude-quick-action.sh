#!/bin/zsh
# Install the "Organize Book with Claude" Finder Quick Action.
#
# 1. Copies the organize-book-files skill into ~/.claude/skills.
# 2. Copies quick-action/Organize Book with Claude.workflow into
#    ~/Library/Services, pointing it at this checkout's launcher script.
# 3. Enables it in Finder's Quick Actions menu and refreshes the Services menu.
set -euo pipefail

project_dir=${0:A:h}
workflow_name="Organize Book with Claude.workflow"
menu_name="Organize Book with Claude"
target=~/Library/Services/$workflow_name

mkdir -p ~/.claude/skills
rm -rf -- ~/.claude/skills/organize-book-files
cp -R "$project_dir/skills/organize-book-files" ~/.claude/skills/
print "Installed skill to ~/.claude/skills/organize-book-files"

chmod +x "$project_dir/quick-action/claude-organize.sh"
rm -rf -- "$target"
cp -R "$project_dir/quick-action/$workflow_name" "$target"
command_string="\"$project_dir/quick-action/claude-organize.sh\" \"\$@\""
plutil -replace actions.0.action.ActionParameters.COMMAND_STRING -string "$command_string" \
    "$target/Contents/document.wflow"

# Switch the copied workflow on for Finder's Quick Actions menu, as Automator
# would when saving it (see install-quick-action.sh for why plistlib is used).
pbs_tmp=$(mktemp -t pbs)
defaults export pbs "$pbs_tmp"
/usr/bin/python3 - "$pbs_tmp" "$menu_name" <<'PY'
import plistlib
import sys

path, name = sys.argv[1], sys.argv[2]
with open(path, "rb") as handle:
    prefs = plistlib.load(handle)
modes = {"ContextMenu": True, "FinderPreview": True, "ServicesMenu": True, "TouchBar": True}
prefs.setdefault("NSServicesStatus", {})[f"(null) - {name} - runWorkflowAsService"] = {
    "presentation_modes": modes
}
with open(path, "wb") as handle:
    plistlib.dump(prefs, handle)
PY
defaults import pbs "$pbs_tmp"
rm -f -- "$pbs_tmp"

/System/Library/CoreServices/pbs -flush
/System/Library/CoreServices/pbs -update
print "Installed $target"
print "Select files or a folder in Finder → right-click → Quick Actions → $menu_name"
