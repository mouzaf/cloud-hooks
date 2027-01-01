# Plan: cloud-hooks (`!!`)

Doel: in **alle** cloud-sessies, project of niet, draait `!! <commando>` het commando zelf en toont de uitvoer.

Laptop/VPS/TUI blijven ongemoeid: alle hooks doen niets als `CLAUDE_CODE_REMOTE != true`.

Tot januari 2027 toonden de hooks ook een git-label per beurt (`stop-hook: <label>`). Dat is weggehaald: te veel code voor te weinig gebruik, en PreToolUse vuurde in nieuwe projectdraden niet meer voor `post_message`.

## Getest gedrag van de harness (2026-10-04)

| Wat | Resultaat |
|---|---|
| Project-sessie herkennen | `CLAUDE_CODE_PROJECTS_SESSION=1` (ook `CLAUDE_CODE_ENTRYPOINT=remote_projects`) |
| Prompt in een project | `<wake …>`-wrapper; het bericht staat in `<message trigger="true" from="human" …>…</message>` |
| Escaping in de wrapper | echte regeleindes; `'`→`&#39;`, `"`→`&#34;`, `&`→`&amp;`, `>`→`&gt;` |
| Spawn-bericht | ook `trigger="true"`, maar `from="system"` |
| Bewerkt bericht | `<wake reason="message-edited">`, `edited="true"`, `trust="peer"`, geen oude tekst |
| Hook-uitvoer in een project | onzichtbaar voor de gebruiker; `additionalContext` bereikt Claude wel |
| Block-`reason` van UserPromptSubmit buiten een project | zichtbaar onder "Prompt blocked by a hook" |
| Hook-wijziging in `~/.claude/settings.json` | wordt midden in een sessie opgepikt |

## Bestanden

| Bestand | Inhoud |
|---|---|
| `hooks/hooks.py` | alle logica, alleen stdlib, systeem-`python3` |
| `hooks/session-start.sh` | zet de CCR Stop-hook stil (elke niet-nul `exit` → `exit 0`) |
| `install.sh` | zet de hooks in `~/.claude/settings.json` van de container |
| `test/test_hooks.py` | `unittest`-tests, ook door pytest op te pakken |
| `harness-watch/` | wekelijkse harness-check, zie de README |
| `.claude/settings.json` | alleen toestemmingen voor de harness-check, geen hooks |

## `hooks.py`

Aanroep: `python3 ~/.claude/cloud-hooks/hooks/hooks.py <event>` (pad zoals `install.sh` het zet) met `<event>` = `user-prompt-submit` of `post-reply`.

- `in_project()`: `CLAUDE_CODE_PROJECTS_SESSION == "1"`.
- `bang_command(prompt)`: geeft het `!!`-commando terug of `None`. In een project: body uit `<message trigger="true" from="human">` halen, alleen als niet `edited="true"`, daarna `html.unescape`.
- `run_bang(cmd)`: `bash -c` in de bewaarde cwd (`/tmp/bang-cwd`), max 25 s, laatste 50 regels.

### Gedrag per event

| Event | Buiten een project | In een project |
|---|---|---|
| UserPromptSubmit | `!!`: uitvoeren, blokkeren, uitvoer als `reason` | `!!`: uitvoeren, niet blokkeren, uitvoer als `additionalContext` met de opdracht hem letterlijk als reply in een codeblok te zetten |
| PostToolUse, matcher `mcp__hearthbot__reply\|mcp__hearthbot__post_message` | n.v.t. | in een `!!`-beurt: `{"continue": false}`, zodat de beurt direct na de reply eindigt |

### Zelfcontrole

Klopt een aanname niet, dan komt er een waarschuwing `⚠ cloud-hooks: <wat> — zie doc/cloud_hooks_plan.md`. Buiten een project via `systemMessage`; in een project via `additionalContext`, met de opdracht aan Claude hem in de reply te zetten. Ook een crash van `hooks.py` in `user-prompt-submit` wordt zo gemeld (een crash in `post-reply` blijft in een project onzichtbaar). Controle:

- project-sessie, prompt of `<message>`-tekst begint met `!!`, maar geen `<message trigger="true">` (niet elke prompt in een project heeft er een, bv. relays van de coordinator; een `!!` midden in zo'n relay telt daarom niet).

### Waarom `post-reply`

Zonder deze hook doet het model na de reply met de `!!`-uitvoer nog twee aanroepen: `no_reply_needed` en een afsluitende, elk met de hele context (±225k tokens). Gemeten op 2026-10-11 kostte dat ±4 s, waarin de draad nog bezig lijkt. `user-prompt-submit` zet bij een `!!` in een project `/tmp/cloud-hooks-bang-turn`. `post-reply` ziet dat bestand na de eerste reply, verwijdert het en geeft `continue: false` terug. Elk ander bericht verwijdert een achtergebleven markering, zodat die nooit een gewone beurt afbreekt.

## De CCR Stop-hook stil zetten (`session-start.sh`)

De harness registreert buiten projecten zelf `/root/.claude/stop-hook-git-check.sh` als Stop-hook (in `/root/.claude/launcher-settings.json`) en schrijft dat script bij elke start opnieuw. Met `exit 2` dwingt die hook Claude te committen en pushen, wat botst met "geen commit/push zonder toestemming". Daarom zet `session-start.sh` elke niet-nul `exit` op `exit 0`. Gevolg: er is geen melding meer over openstaand git-werk. Nieuwe projectdraden hebben het script niet (gezien 2027-01-01); dan doet `session-start.sh` niets.

## Registratie (`install.sh`)

`install.sh` zet de hooks in de gebruikersinstellingen (`~/.claude/settings.json`), niet in die van een repo: die laden niet in projecten met meerdere repo's. Eerst verdwijnen alle eerdere regels van deze repo, bij elk event (dus ook de oude `PreToolUse`- en `Stop`-regels van het git-label); andere hooks blijven staan.

- `SessionStart`: `session-start.sh`.
- `UserPromptSubmit`: `hooks.py user-prompt-submit`.
- `PostToolUse`, matcher `mcp__hearthbot__reply|mcp__hearthbot__post_message`: `hooks.py post-reply`. Oudere draden hebben `reply`, nieuwere (gezien 2027-01-01) `post_message`.

## Tests

`test/test_hooks.py` met `unittest` (de systeem-`python3` heeft geen pytest; `python3 -m unittest test.test_hooks` werkt niet omdat de stdlib zelf een package `test` heeft):

```
python3 test/test_hooks.py
```

## Bekende beperkingen

- In een project kost `!!` een kleine model-call; de uitvoer is zo letterlijk als Claude hem overneemt. Na die reply stopt `post-reply` de beurt.
- `!!` buiten het permissiesysteem om, geen tty, max 25 s.

## Teststappen

**Buiten een project:**

1. `!! pwd` → geblokkeerd, uitvoer zichtbaar onder "Prompt blocked by a hook".
2. `!! cd /tmp` en daarna `!! pwd` → `/tmp`.

**In een project:**

3. `!! echo 'a' && echo b > /tmp/x; cat /tmp/x` → reply met `$ echo 'a' && …` en daaronder `a` en `b`, in een codeblok.
4. Bewerk dat bericht → het commando draait niet opnieuw.
5. Na `!! date` eindigt de beurt direct na de reply: in het transcript volgt er geen `no_reply_needed` meer.

**Overal:** `python3 test/test_hooks.py` → alles groen, en geen `⚠ cloud-hooks`-waarschuwing tijdens stap 1 t/m 5.
