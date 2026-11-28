#!/bin/bash
# Print the POSIX path of each item selected in the frontmost Finder window, one per line.
# Prints nothing when nothing is selected. The first run asks for permission to control Finder.
osascript <<'APPLESCRIPT'
tell application "Finder"
	set picked to selection as alias list
	set output to ""
	repeat with anItem in picked
		set output to output & (POSIX path of anItem) & linefeed
	end repeat
	return output
end tell
APPLESCRIPT
