#!/bin/zsh
# Launcher for the "Organize Book with Claude" Finder Quick Action.
#
# Receives the selected Finder items as arguments and opens a new Terminal
# window running Claude Code with the organize-book-files skill, passing the
# selection as the skill's input. Claude starts in the folder that contains the
# first selected item, so it can read and move the files there.
set -euo pipefail

if (( $# == 0 )); then
    osascript -e 'display alert "Organize Book with Claude" message "Select at least one file or folder first."'
    exit 1
fi

# Automator runs with a minimal PATH, so look for claude in the usual places.
claude_bin=""
for candidate in "$HOME/.local/bin/claude" /opt/homebrew/bin/claude /usr/local/bin/claude; do
    if [[ -x $candidate ]]; then claude_bin=$candidate; break; fi
done
if [[ -z $claude_bin ]]; then
    # Fall back to the user's login-shell PATH (npm, mise, asdf, custom bin dirs).
    claude_bin=$(/bin/zsh -lc 'command -v claude' 2>/dev/null) || claude_bin=""
fi
if [[ -z $claude_bin || ! -x $claude_bin ]]; then
    osascript -e 'display alert "Organize Book with Claude" message "Couldn’t find the claude command. Install Claude Code first."'
    exit 1
fi

# One double-quoted path per line, the format the skill's Step 0 expects. A path
# that itself contains a double quote or a newline couldn't be read back
# unambiguously, so refuse it instead of risking the wrong file.
prompt="/organize-book-files"
for item in "$@"; do
    if [[ $item == *\"* || $item == *$'\n'* ]]; then
        osascript - "$item" <<'APPLESCRIPT'
on run argv
    display alert "Organize Book with Claude" message "Rename this item first. Its name contains a double quote or a line break:" & return & return & item 1 of argv
end run
APPLESCRIPT
        exit 1
    fi
    prompt+=$'\n'"\"${item%/}\""
done
work_dir=${1%/}
work_dir=${work_dir:h}

# A .command file opens in a new Terminal window and runs there. It lives in its
# own temporary folder and removes that folder first, so nothing is left behind.
launch_dir=$(mktemp -d -t organize-book)
launcher=$launch_dir/organize-book.command
{
    print -r -- '#!/bin/zsh'
    print -r -- 'rm -rf -- "${0:h}"'
    print -r -- "cd ${(q)work_dir}"
    print -r -- "exec ${(q)claude_bin} ${(q)prompt}"
} > "$launcher"
chmod +x "$launcher"
open -a Terminal "$launcher"
