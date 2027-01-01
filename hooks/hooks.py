#!/usr/bin/env python3
"""Hooks voor cloud-sessies: `!! <commando>`, in project- en niet-project-
sessies. Zie doc/cloud_hooks_plan.md.

Aanroep vanuit ~/.claude/settings.json (gezet door install.sh):
    python3 hooks.py user-prompt-submit | post-reply

Alleen stdlib en de systeem-python3: hooks draaien ook als de venv er (nog)
niet is. Buiten cloud-sessies doet dit script niets; laptop/VPS/TUI hebben
een echte shell met `!` bash mode.

Het harness-formaat waar dit op leunt (de prompt-wrapper in projecten) is niet gedocumenteerd en kunnen veranderen. Elke
afwijking wordt daarom zichtbaar gemeld als waarschuwing in plaats van stil
genegeerd: anders merkt niemand dat een hook niet meer werkt.
"""
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# /tmp: buiten de repo, verdwijnt met de container.
CWD_FILE = Path('/tmp/bang-cwd')
# Bestaat tijdens een `!!`-beurt in een project, tot de reply met de uitvoer
# geplaatst is; post-reply beëindigt de beurt dan.
BANG_TURN_FILE = Path('/tmp/cloud-hooks-bang-turn')

BANG_TIMEOUT = 25  # hook-timeout is 30 s; daarboven gooit CC de uitvoer weg
BANG_MAX_LINES = 50

MESSAGE_RE = re.compile(r'<message\b([^>]*)>(.*?)</message>', re.DOTALL)
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
BANG_INTENT_RE = re.compile(r'\A\s*!!|<message\b[^>]*>\s*!!')


def warning(what):
    return f'⚠ cloud-hooks: {what} — zie doc/cloud_hooks_plan.md'


def in_project():
    return os.environ.get('CLAUDE_CODE_PROJECTS_SESSION') == '1'


# --- `!!` -------------------------------------------------------------------

def trigger_message(prompt):
    """(attributen, body) van de <message trigger="true"> in een project-
    wrapper, of None. Body is ge-unescaped."""
    for m in MESSAGE_RE.finditer(prompt):
        attrs = dict(ATTR_RE.findall(m.group(1)))
        if attrs.get('trigger') == 'true':
            return attrs, html.unescape(m.group(2))
    return None


def bang_command(prompt, project):
    """(commando of None, waarschuwingen). Een leeg commando betekent `!!`
    zonder argument."""
    text = prompt
    if project:
        found = trigger_message(prompt)
        if found is None:
            # Niet elke prompt in een project heeft een trigger-message
            # (relays, cross-session-berichten); alleen waarschuwen als het
            # er op lijkt dat iemand een `!!` bedoelde: een kale prompt die
            # ermee begint, of een <message> waarvan de tekst ermee begint.
            # Een `!!` elders (bv. een relay die over `!!` praat) telt niet.
            if not BANG_INTENT_RE.search(prompt):
                return None, []
            return None, [warning('`!!` gezien, maar geen '
                                  '<message trigger="true"> in de prompt')]
        attrs, text = found
        # Een bewerking zou het commando opnieuw draaien.
        if attrs.get('from') != 'human' or attrs.get('edited') == 'true':
            return None, []
    if text != '!!' and not text.startswith('!! '):
        return None, []
    cmd = text[3:]
    return (cmd if cmd.strip() else ''), []


def run_bang(cmd):
    """Uitvoer zoals die getoond wordt: `$ cmd`, laatste regels, status."""
    try:
        cwd = CWD_FILE.read_text().strip()
    except OSError:
        cwd = ''
    if not os.path.isdir(cwd):
        cwd = os.environ.get('CLAUDE_PROJECT_DIR') or os.getcwd()
    # pwd via EXIT-trap, zodat ook een `exit` in het commando de cwd bewaart.
    script = 'trap "pwd > \\"$CWDFILE\\"" EXIT; eval "$1"'
    proc = subprocess.run(
        ['timeout', '-k', '2', str(BANG_TIMEOUT), 'bash', '-c', script, '_', cmd],
        cwd=cwd, env={**os.environ, 'CWDFILE': str(CWD_FILE)},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT)
    lines = proc.stdout.decode(errors='replace').splitlines()
    msg = [f'$ {cmd}'] + lines[-BANG_MAX_LINES:]
    if len(lines) > BANG_MAX_LINES:
        msg.append(f'[… {len(lines) - BANG_MAX_LINES} regels afgekapt, '
                   f'laatste {BANG_MAX_LINES} getoond]')
    if proc.returncode == 124:
        msg.append(f'[timeout na {BANG_TIMEOUT} s]')
    if proc.returncode != 0:
        msg.append(f'[exit {proc.returncode}]')
    return '\n'.join(msg)


USAGE = (f'gebruik: !! <commando>   (shell in cwd van vorige !!, geen tty, '
         f'max {BANG_TIMEOUT} s, laatste {BANG_MAX_LINES} regels)')


# --- events -----------------------------------------------------------------

def project_context(text):
    """Hook-uitvoer is in een project onzichtbaar: alleen wat Claude met de
    berichttools post, komt bij de gebruiker. additionalContext bereikt
    Claude wel."""
    return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit',
                                   'additionalContext': text}}


def warning_context(warnings):
    return project_context('Zet deze waarschuwing van de cloud-hooks '
                           'letterlijk in je reply:\n' + '\n'.join(warnings))


def user_prompt_submit(data):
    project = in_project()
    cmd, warnings = bang_command(data.get('prompt') or '', project)
    if project:
        # Een markering van een eerdere beurt (geen reply gekomen) mag de
        # eerste reply van deze beurt niet afbreken.
        BANG_TURN_FILE.unlink(missing_ok=True)
        if cmd is None:
            return warning_context(warnings) if warnings else None
        BANG_TURN_FILE.touch()
        out = run_bang(cmd) if cmd else USAGE
        return project_context(
            'Dit bericht is een `!!`-commando; de hook heeft het al '
            'uitgevoerd. Plaats de uitvoer hieronder letterlijk als reply '
            'in één codeblok (met een fence die niet in de uitvoer '
            'voorkomt), zonder verdere tekst en zonder verder iets te '
            'doen.\n\n' + out)
    result = {}
    if warnings:
        result['systemMessage'] = '\n'.join(warnings)
    if cmd is not None:
        # Blokkeren: geen model-call, en `reason` toont de app uitklapbaar
        # onder "Prompt blocked by a hook".
        result.update({
            'decision': 'block',
            'reason': run_bang(cmd) if cmd else USAGE,
            'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit',
                                   'suppressOriginalPrompt': True}})
    return result or None


def post_reply(data):
    """Na de reply met de `!!`-uitvoer de beurt beëindigen. Zonder dit doet
    het model nog twee aanroepen (no_reply_needed en een afsluitende), elk met
    de hele context: ±4 s waarin de draad nog bezig lijkt."""
    if not in_project():
        return None
    try:
        BANG_TURN_FILE.unlink()
    except FileNotFoundError:
        return None
    return {'continue': False, 'stopReason': '`!!`-uitvoer geplaatst',
            'suppressOutput': True}


EVENTS = {
    'user-prompt-submit': user_prompt_submit,
    'post-reply': post_reply,
}


def main():
    if os.environ.get('CLAUDE_CODE_REMOTE') != 'true':
        return
    event = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        data = json.load(sys.stdin)
        result = EVENTS[event](data)
    except Exception as e:  # noqa: BLE001 - een hook mag nooit stil falen
        what = warning(f'{event or "?"}: {type(e).__name__}: {e}')
        # In een project ziet alleen Claude iets, en alleen bij
        # UserPromptSubmit; een fout in post-reply blijft daar onzichtbaar.
        if in_project() and event == 'user-prompt-submit':
            result = warning_context([what])
        else:
            result = {'systemMessage': what}
    if result:
        json.dump(result, sys.stdout, ensure_ascii=False)


if __name__ == '__main__':
    main()
