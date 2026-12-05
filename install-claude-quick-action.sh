#!/bin/zsh
# Install the "Organize Book with Claude" Finder Quick Action.
#
# 1. Copies the organize-book-files skill into ~/.claude/skills.
# 2. Copies quick-action/Organize Book with Claude.workflow into
#    ~/Library/Services, pointing it at this checkout's launcher script.
# 3. Enables it in Finder's Quick Actions menu and refreshes the Services menu.
#
# Both copies are staged next to their destination first and only swapped in
# once complete, so a failed or interrupted install leaves the old one working.
set -euo pipefail

project_dir=${0:A:h}
workflow_name="Organize Book with Claude.workflow"
menu_name="Organize Book with Claude"

# Replace directory $2 with a copy of directory $1, staging the copy first.
install_dir() {
    local source=$1 target=$2
    local staged=$target.installing.$$ previous=$target.previous.$$
    rm -rf -- "$staged"
    cp -R "$source" "$staged"
    [[ -e $target ]] && mv -- "$target" "$previous"
    if ! mv -- "$staged" "$target"; then
        [[ -e $previous ]] && mv -- "$previous" "$target"
        return 1
    fi
    rm -rf -- "$previous"
}

mkdir -p ~/.claude/skills ~/Library/Services
install_dir "$project_dir/skills/organize-book-files" ~/.claude/skills/organize-book-files
print "Installed skill to ~/.claude/skills/organize-book-files"

# Point the workflow at this checkout before swapping it in. The launcher path
# is shell-quoted because Automator runs COMMAND_STRING through zsh.
chmod +x "$project_dir/quick-action/claude-organize.sh"
staged_workflow=$(mktemp -d -t organize-book-workflow)/$workflow_name
cp -R "$project_dir/quick-action/$workflow_name" "$staged_workflow"
command_string="${(q)project_dir}/quick-action/claude-organize.sh \"\$@\""
plutil -replace actions.0.action.ActionParameters.COMMAND_STRING -string "$command_string" \
    "$staged_workflow/Contents/document.wflow"
target=~/Library/Services/$workflow_name
install_dir "$staged_workflow" "$target"
rm -rf -- "${staged_workflow:h}"

# Switch the copied workflow on for Finder's Quick Actions menu, as Automator
# would when saving it. Only this one entry is changed, with plutil, so other
# Quick Actions' settings in the same preferences are left alone.
pbs_tmp=$(mktemp -t pbs)
defaults export pbs "$pbs_tmp"
plutil -insert NSServicesStatus -dictionary "$pbs_tmp" 2>/dev/null || true
plutil -replace "NSServicesStatus.(null) - $menu_name - runWorkflowAsService" -json \
    '{"presentation_modes":{"ContextMenu":true,"FinderPreview":true,"ServicesMenu":true,"TouchBar":true}}' \
    "$pbs_tmp"
defaults import pbs "$pbs_tmp"
rm -f -- "$pbs_tmp"

/System/Library/CoreServices/pbs -flush
/System/Library/CoreServices/pbs -update
print "Installed $target"
print "Select files or a folder in Finder → right-click → Quick Actions → $menu_name"
