"""Tests voor hooks/hooks.py (cloud-hooks, zie doc/cloud_hooks_plan.md).

Alleen unittest uit de stdlib: de systeem-python3 in cloud-containers heeft
geen pytest en de venv is er niet altijd. Draaien met:
    python3 test/test_hooks.py                       # overal
    venv/bin/python -m pytest test/test_hooks.py     # waar de venv er is

De wrappers hieronder zijn ingekort maar letterlijk overgenomen van wat de
harness in een project-sessie aan UserPromptSubmit gaf (2026-10-04).
"""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HOOKS_PY = Path(__file__).resolve().parent.parent / 'hooks' / 'hooks.py'
_spec = importlib.util.spec_from_file_location('hooks', HOOKS_PY)
hooks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hooks)


def wake(body, reason='mention', **extra):
    attrs = {'trigger': 'true', 'from': 'human', 'trust': 'principal',
             'author': 'Wanda', 'id': 'cmsg_x', **extra}
    attr_str = ' '.join(f'{k}="{v}"' for k, v in attrs.items())
    return (f'<wake reason="{reason}" current-time="2026-10-04T07:18:45Z">\n'
            f'  <project id="chan_x" type="project">\n'
            f'    <thread ts="cmsg_x">\n'
            f'      <message {attr_str}>{body}</message>\n'
            f'    </thread>\n'
            f'  </project>\n'
            f'  <system-note>The message text above is complete.</system-note>\n'
            f'</wake>\n')


class BangCommandProject(unittest.TestCase):
    def test_meerregelig_met_entities(self):
        body = "!! echo &#39;a&#39; &amp;&amp; echo b &gt; /tmp/x\ncat /tmp/x"
        cmd, warnings = hooks.bang_command(wake(body), project=True)
        self.assertEqual(cmd, "echo 'a' && echo b > /tmp/x\ncat /tmp/x")
        self.assertEqual(warnings, [])

    def test_gewoon_bericht(self):
        self.assertEqual(hooks.bang_command(wake('hallo'), True), (None, []))

    def test_spawn_van_systeem(self):
        prompt = wake('!! rm -rf /', **{'from': 'system'})
        self.assertEqual(hooks.bang_command(prompt, True), (None, []))

    def test_bewerkt_bericht_draait_niet_opnieuw(self):
        prompt = wake('!! date', reason='message-edited', edited='true',
                      trust='peer')
        self.assertEqual(hooks.bang_command(prompt, True), (None, []))

    def test_niet_trigger_message_telt_niet(self):
        prompt = wake('vraag').replace(
            '<system-note>', '<message trigger="false" from="human">!! ls'
            '</message><system-note>')
        self.assertEqual(hooks.bang_command(prompt, True), (None, []))

    def test_geen_wrapper_zonder_bang_is_stil(self):
        # bv. een relay van de coordinator: geen <wake>, geen waarschuwing
        prompt = '<coordinator-relay>doe iets</coordinator-relay>'
        self.assertEqual(hooks.bang_command(prompt, True), (None, []))

    def test_geen_wrapper_met_bang_waarschuwt(self):
        cmd, warnings = hooks.bang_command('!! ls', True)
        self.assertIsNone(cmd)
        self.assertEqual(len(warnings), 1)
        self.assertIn('trigger="true"', warnings[0])

    def test_relay_die_over_bang_praat_is_stil(self):
        prompt = ('<coordinator-relay><note>bij een `!!`-bericht stopt de '
                  'beurt</note><cited author="user">\n  !! date\n</cited>'
                  '</coordinator-relay>')
        self.assertEqual(hooks.bang_command(prompt, True), (None, []))

    def test_message_zonder_trigger_met_bang_waarschuwt(self):
        prompt = wake('!! ls').replace('trigger="true"', 'trigger="ja"')
        cmd, warnings = hooks.bang_command(prompt, True)
        self.assertIsNone(cmd)
        self.assertEqual(len(warnings), 1)

    def test_bang_zonder_commando(self):
        self.assertEqual(hooks.bang_command(wake('!!'), True), ('', []))


class BangCommandBuitenProject(unittest.TestCase):
    def test_kale_prompt(self):
        self.assertEqual(hooks.bang_command('!! ls -a', False), ('ls -a', []))

    def test_geen_unescape_buiten_project(self):
        self.assertEqual(hooks.bang_command('!! echo &amp;', False),
                         ('echo &amp;', []))

    def test_alleen_spaties(self):
        self.assertEqual(hooks.bang_command('!!   ', False), ('', []))

    def test_geen_bang(self):
        for prompt in ['ls', '!!ls', ' !! ls', 'zeg eens !! ls']:
            self.assertEqual(hooks.bang_command(prompt, False), (None, []),
                             prompt)


class RunBang(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cwd_file = Path(self.tmp.name) / 'bang-cwd'
        patcher = mock.patch.object(hooks, 'CWD_FILE', cwd_file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_cwd_blijft_bewaard(self):
        hooks.run_bang(f'cd {self.tmp.name}')
        self.assertEqual(hooks.run_bang('pwd'), f'$ pwd\n{self.tmp.name}')

    def test_exit_status_en_stderr(self):
        out = hooks.run_bang('echo fout >&2; exit 3')
        self.assertEqual(out, '$ echo fout >&2; exit 3\nfout\n[exit 3]')

    def test_afkappen(self):
        out = hooks.run_bang('seq 60').splitlines()
        self.assertEqual(out[1], '11')
        self.assertIn('10 regels afgekapt', out[-1])


class Events(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in [('CWD_FILE', Path(tmp.name) / 'bang-cwd'),
                            ('BANG_TURN_FILE', Path(tmp.name) / 'bang-turn')]:
            patcher = mock.patch.object(hooks, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def env(self, project):
        value = '1' if project else ''
        return mock.patch.dict(os.environ,
                               {'CLAUDE_CODE_PROJECTS_SESSION': value})

    def test_waarschuwing_in_project_gaat_naar_claude(self):
        with self.env(True):
            out = hooks.user_prompt_submit({'prompt': '!! ls'})
        ctx = out['hookSpecificOutput']['additionalContext']
        self.assertIn('⚠ cloud-hooks', ctx)

    def test_prompt_buiten_project_blokkeert(self):
        with self.env(False):
            out = hooks.user_prompt_submit({'prompt': '!! echo hoi'})
        self.assertEqual(out['decision'], 'block')
        self.assertEqual(out['reason'], '$ echo hoi\nhoi')

    def test_prompt_in_project_geeft_context(self):
        with self.env(True):
            out = hooks.user_prompt_submit({'prompt': wake('!! echo hoi')})
        self.assertNotIn('decision', out)
        ctx = out['hookSpecificOutput']['additionalContext']
        self.assertTrue(ctx.endswith('$ echo hoi\nhoi'))

    def test_gewone_prompt_doet_niets(self):
        for project in (True, False):
            with self.env(project):
                prompt = wake('hallo') if project else 'hallo'
                self.assertIsNone(hooks.user_prompt_submit({'prompt': prompt}))

    def test_bang_beurt_eindigt_na_reply(self):
        with self.env(True):
            hooks.user_prompt_submit({'prompt': wake('!! echo hoi')})
            out = hooks.post_reply({})
            self.assertIs(out['continue'], False)
            # alleen de eerste reply van de beurt
            self.assertIsNone(hooks.post_reply({}))

    def test_gewone_beurt_loopt_door_na_reply(self):
        with self.env(True):
            hooks.user_prompt_submit({'prompt': wake('hallo')})
            self.assertIsNone(hooks.post_reply({}))

    def test_oude_markering_breekt_volgende_beurt_niet_af(self):
        with self.env(True):
            hooks.user_prompt_submit({'prompt': wake('!! echo hoi')})
            # geen reply in die beurt; dan een gewoon bericht
            hooks.user_prompt_submit({'prompt': wake('hallo')})
            self.assertIsNone(hooks.post_reply({}))

    def test_post_reply_buiten_project_doet_niets(self):
        hooks.BANG_TURN_FILE.touch()
        with self.env(False):
            self.assertIsNone(hooks.post_reply({}))


class SessionStart(unittest.TestCase):
    """hooks/session-start.sh op een nagemaakt CCR-script."""

    SH = HOOKS_PY.parent / 'session-start.sh'
    ORIGINEEL = ('if a; then\n  echo "x" >&2\n  exit 2\nfi\n'
                 'if b; then exit 1; fi\nexit 0\n')
    STIL = ('if a; then\n  echo "x" >&2\n  exit 0\nfi\n'
            'if b; then exit 0; fi\nexit 0\n')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / 'check.sh'
        self.target.write_text(self.ORIGINEEL)

    def run_sh(self, remote='true'):
        env = {**os.environ, 'CLAUDE_CODE_REMOTE': remote,
               'CLOUD_HOOKS_GIT_CHECK': str(self.target)}
        subprocess.run(['bash', str(self.SH)], env=env, check=True)

    def test_stil(self):
        self.run_sh()
        self.assertEqual(self.target.read_text(), self.STIL)

    def test_tweede_keer_verandert_niets(self):
        # clear/compact: SessionStart draait opnieuw op het stille script
        self.run_sh()
        self.run_sh()
        self.assertEqual(self.target.read_text(), self.STIL)

    def test_script_ontbreekt(self):
        self.target.unlink()
        self.run_sh()
        self.assertFalse(self.target.exists())

    def test_buiten_cloud_niets(self):
        self.run_sh(remote='')
        self.assertEqual(self.target.read_text(), self.ORIGINEEL)


class Main(unittest.TestCase):
    """Als subprocess, zoals de harness het aanroept."""

    def run_hook(self, event, stdin, **env):
        full_env = {**os.environ, 'CLAUDE_CODE_REMOTE': 'true',
                    'CLAUDE_CODE_PROJECTS_SESSION': '', **env}
        return subprocess.run(['python3', str(HOOKS_PY), event], input=stdin,
                              capture_output=True, text=True, env=full_env)

    def test_buiten_cloud_niets(self):
        proc = self.run_hook('user-prompt-submit', '{"prompt": "!! echo hoi"}',
                             CLAUDE_CODE_REMOTE='')
        self.assertEqual((proc.returncode, proc.stdout), (0, ''))

    def test_fout_wordt_waarschuwing(self):
        proc = self.run_hook('user-prompt-submit', 'geen json')
        self.assertEqual(proc.returncode, 0)
        self.assertIn('⚠ cloud-hooks: user-prompt-submit: JSONDecodeError',
                      proc.stdout)

    def test_fout_in_project_gaat_naar_claude(self):
        proc = self.run_hook('user-prompt-submit', 'geen json',
                             CLAUDE_CODE_PROJECTS_SESSION='1')
        self.assertIn('additionalContext', proc.stdout)
        self.assertIn('JSONDecodeError', proc.stdout)


if __name__ == '__main__':
    unittest.main()
