#!/bin/bash
# Zet de cloud-hooks in ~/.claude/settings.json van de container.
#
# Bedoeld voor het setup-script van een cloud environment, na een clone van
# deze repo:
#     git clone --depth 1 https://github.com/mouzaf/cloud-hooks ~/.claude/cloud-hooks
#     ~/.claude/cloud-hooks/install.sh
#
# Gebruikersinstellingen, niet de .claude/settings.json van een repo: die
# laatste laadt niet in projecten met meerdere repo's (getest 2026-10-05).
# Nogmaals draaien is veilig: eerdere regels van deze repo worden vervangen,
# instellingen van anderen blijven staan.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SETTINGS="${HOME}/.claude/settings.json"

mkdir -p "$(dirname "$SETTINGS")"
python3 - "$HERE" "$SETTINGS" <<'EOF'
import json, sys
from pathlib import Path

here, settings = sys.argv[1], Path(sys.argv[2])
hooks_py = f'python3 "{here}/hooks/hooks.py"'
# De berichttool in een projectdraad: oudere draden hebben `reply`, nieuwere
# (gezien 2027-01-01) `post_message`. Beide hebben een veld `text`.
# Let op: in een nieuwe draad vuurde PreToolUse op 2027-01-01 niet voor
# post_message (wel voor andere hearthbot-tools), PostToolUse wel.
reply_tools = 'mcp__hearthbot__reply|mcp__hearthbot__post_message'


def entry(command, matcher=None):
    e = {'hooks': [{'type': 'command', 'command': command}]}
    if matcher:
        e['matcher'] = matcher
    return e


ours = {
    'SessionStart': [entry(f'"{here}/hooks/session-start.sh"')],
    'UserPromptSubmit': [entry(f'{hooks_py} user-prompt-submit')],
    'PreToolUse': [entry(f'{hooks_py} pre-reply', reply_tools)],
    'PostToolUse': [entry(f'{hooks_py} post-reply', reply_tools)],
    'Stop': [entry(f'{hooks_py} stop')],
}


def is_ours(e):
    return any(here in h.get('command', '') for h in e.get('hooks', []))


s = json.loads(settings.read_text()) if settings.exists() else {}
hooks = s.setdefault('hooks', {})
for event, entries in ours.items():
    hooks[event] = [e for e in hooks.get(event, []) if not is_ours(e)] + entries
settings.write_text(json.dumps(s, indent=2) + '\n')
print(f'cloud-hooks: {len(ours)} hooks gezet in {settings}')
EOF

# `wanda_url` print de claude.ai-link van deze sessie. Een script in PATH in
# plaats van een alias, zodat het ook in niet-interactieve shells (Claude's
# Bash-tool) werkt. Overschrijven bij elke run houdt dit herhaalbaar.
cat > /usr/local/bin/wanda_url <<'URL'
#!/bin/bash
echo "https://claude.ai/code/${CLAUDE_CODE_REMOTE_SESSION_ID/#cse_/session_}"
URL
chmod +x /usr/local/bin/wanda_url
echo 'cloud-hooks: /usr/local/bin/wanda_url gezet'

# `wanda_renew` haalt de nieuwste main op en draait dit script en
# session-start.sh opnieuw, voor een lopende sessie waarin het gecachete
# setup-script een oudere versie zette of SessionStart nooit draaide.
# session-start.sh is herhaalbaar: een al gepatcht git-check-script laat het
# staan. Bash leest het {}-blok in zijn geheel voordat het iets uitvoert, dus
# het maakt niet uit dat install.sh wanda_renew intussen overschrijft.
cat > /usr/local/bin/wanda_renew <<RENEW
#!/bin/bash
set -euo pipefail
{
    cd "$HERE"
    git fetch --depth 1 origin main
    git reset --hard FETCH_HEAD
    ./install.sh
    ./hooks/session-start.sh
    exit
}
RENEW
chmod +x /usr/local/bin/wanda_renew
echo 'cloud-hooks: /usr/local/bin/wanda_renew gezet'
