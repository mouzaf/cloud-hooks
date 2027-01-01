#!/bin/bash
# Zet de CCR (Claude Code Remote) Stop hook stil: elke niet-nul `exit` wordt
# `exit 0`. Alleen in Claude Code on the web.
#
# Met `exit 2` dwingt die hook Claude te committen/pushen (zie CLAUDE.md: geen
# commit/push zonder expliciete toestemming); met `exit 1` toont de app zijn
# stderr als hook-fout, een beurt te laat. Nieuwe projectdraden hebben het
# script niet (gezien 2027-01-01); dan doet dit niets.
#
# Aangeroepen vanuit ~/.claude/settings.json (SessionStart, gezet door
# install.sh), bij elke bron (startup, resume, clear, compact). Herhaalbaar:
# op een al stil script verandert de sed niets.

# Overschrijfbaar voor test/test_hooks.py.
target=${CLOUD_HOOKS_GIT_CHECK:-/root/.claude/stop-hook-git-check.sh}

[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
[ -f "$target" ] || exit 0
sed -i -E 's/\bexit +[1-9][0-9]*\b/exit 0/g' "$target"
