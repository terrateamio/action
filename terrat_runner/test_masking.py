import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import masking
import run_state
import work_build_tree
import workflow_step_env
import workflow_step_infracost_setup
from runtime.github_actions import runtime as github_actions
from runtime.github_actions import workflow_step_update_terrateam_github_token as update_token

HERE = os.path.dirname(os.path.abspath(__file__))


class FakeRuntime(github_actions.Runtime):
    def __init__(self):
        self.secrets = []

    def set_secret(self, secret):
        self.secrets.append(secret)


def _state(secrets=(), env=None, repo_config=None):
    state = run_state.create(
        api_base_url='https://example.com/api',
        api_token='api-token',
        repo_config=repo_config or {},
        result_version=2,
        runtime=FakeRuntime(),
        env={'PATH': os.environ['PATH'], **(env or {})},
        sha='sha',
        work_manifest={},
        work_token='work-token',
        working_dir='.')
    return state._replace(secrets=set(secrets))


class MaskTest(unittest.TestCase):
    def test_masks_nested_strings_and_keeps_other_values(self):
        value = {'a': ['x s3cret y', 1, None], 'b': {'c': True, 'd': 's3cret'}}
        self.assertEqual(masking.mask(_state(['s3cret']), value),
                         {'a': ['x *** y', 1, None], 'b': {'c': True, 'd': '***'}})

    def test_masks_the_longest_secret_first(self):
        self.assertEqual(masking.mask(_state(['abc', 'abcdef']), 'abcdef abc'), '*** ***')

    def test_keeps_an_exact_match_of_unmasked(self):
        self.assertEqual(masking.mask(_state(['prod']), ['prod', 'x/prod'], set(['prod'])),
                         ['prod', 'x/***'])

    def test_masks_a_secret_that_the_value_declares(self):
        self.assertEqual(masking.mask(_state(), ['::add-mask::s3cret\n', 'is s3cret']),
                         ['::add-mask::***\n', 'is ***'])

    def test_ignores_an_empty_declaration(self):
        self.assertEqual(masking.mask(_state(), '::add-mask::\nabc'), '::add-mask::\nabc')


class RegisterTest(unittest.TestCase):
    def test_combine_secrets_registers_the_secrets_of_a_worker(self):
        state = run_state.combine_secrets(_state(['a']), _state(['a', 'b']))
        self.assertEqual(state.secrets, set(['a', 'b']))
        self.assertEqual(state.runtime.secrets, ['b'])

    def test_installation_token(self):
        response = SimpleNamespace(status_code=200, json=lambda: {'access_token': 'ghs_token'})
        with mock.patch.object(update_token.api, 'work_manifest_post', return_value=response):
            result = update_token.run(_state(), {})

        self.assertEqual(result.state.secrets, set(['ghs_token']))
        self.assertEqual(result.state.runtime.secrets, ['ghs_token'])
        self.assertEqual(result.state.env['TERRATEAM_GITHUB_TOKEN'], 'ghs_token')

    def test_infracost_key(self):
        error = subprocess.CalledProcessError(1, ['infracost'], output='failed')
        with tempfile.TemporaryDirectory() as tmpdir, \
             mock.patch.object(workflow_step_infracost_setup, '_run_retry', side_effect=error):
            state = _state(env={'INFRACOST_API_KEY': 'ico-key\n'})._replace(tmpdir=tmpdir)
            result = workflow_step_infracost_setup.run(state, {'currency': 'USD'})

        self.assertFalse(result.success)
        self.assertEqual(result.state.secrets, set(['ico-key']))


class BuilderTest(unittest.TestCase):
    def _msg(self, module, name):
        state = _state(['s3cret'], repo_config={name: {'enabled': True, 'script': 'exit 1'}})
        output = (SimpleNamespace(returncode=1), 'out s3cret', 'err s3cret')
        with mock.patch.object(module.cmd, 'run_with_output', return_value=output), \
             mock.patch.object(module.api, 'work_manifest_put') as put:
            module.run(state)
        return put.call_args[1]['json']['msg']

    def test_tree_builder(self):
        self.assertEqual(self._msg(work_build_tree, 'tree_builder'), 'err ***\nout ***')


class EnvSourceTest(unittest.TestCase):
    def test_sets_the_secrets_before_it_logs(self):
        with tempfile.NamedTemporaryFile('w', suffix='.sh') as script:
            script.write('export PW=s3cret\necho "PW is $PW"\n')
            script.flush()
            state = _state()
            known = []

            with mock.patch.object(
                    workflow_step_env.logging, 'info',
                    side_effect=lambda *_args: known.append(list(state.runtime.secrets))):
                result = workflow_step_env.run(
                    state, {'method': 'source', 'cmd': [script.name], 'sensitive': True})

        self.assertTrue(result.success)
        self.assertEqual(result.payload['text'], 'PW is s3cret\n')
        self.assertEqual(len(known), 1)
        self.assertIn('s3cret', known[0])


class GithubLogTest(unittest.TestCase):
    def test_declares_a_secret_before_the_log_shows_it(self):
        code = '''
import cmd, os, run_state, sys
from runtime.github_actions import runtime as github_actions
state = run_state.create(
    'u', 't', {}, 2, github_actions.Runtime(), dict(os.environ), 's', {}, 'w', '.')
state = run_state.set_secret(state, 'first')
sys.stderr.write('is first\\n')
cmd.run_with_output(state, {'cmd': ['sh', '-c', 'echo "::add-mask::second"; echo "is second"']})
'''
        proc = subprocess.run([sys.executable, '-c', code],
                              cwd=HERE,
                              stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,
                              text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(proc.stdout.splitlines(),
                         ['::add-mask::first', 'is first',
                          '::add-mask::second', 'cwd=.: stdout: is second'])


# The mask replaces the streams of the process, so each case has its own process.
GITLAB_PRELUDE = '''
import json, logging, os, sys
logging.basicConfig(level=logging.DEBUG)
import cmd, dir_exec, run_state
from runtime.gitlab_ci import runtime as gitlab_ci
runtime = gitlab_ci.Runtime()
state = run_state.create('u', 't', {}, 2, runtime, dict(os.environ), 's', {}, 'w', '.')
'''


class GitlabLogTest(unittest.TestCase):
    def _log(self, code, **env):
        proc = subprocess.run([sys.executable, '-c', GITLAB_PRELUDE + code],
                              cwd=HERE,
                              env={**os.environ, **env},
                              capture_output=True,
                              text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout + proc.stderr

    def test_masks_the_command_and_its_output(self):
        log = self._log('''
state = run_state.set_secret(state, os.environ['PW'])
_, stdout, _ = cmd.run_with_output(state, {'cmd': ['sh', '-c', 'echo "out ${PW}"; echo "err $PW" >&2']})
assert stdout == 'out s3cret\\n'
print('print', os.environ['PW'])
''', PW='s3cret')
        self.assertNotIn('s3cret', log)
        for expected in ('echo "out ***"', 'stdout: out ***', 'stderr: err ***', 'print ***'):
            self.assertIn(expected, log)

    def test_masks_each_form_of_a_secret_with_many_lines(self):
        secret = '{\n  "key": "it\'s-a-private-key",\n}\n'
        log = self._log('''
state = run_state.set_secret(state, os.environ['PW'])
cmd.run_with_output(state, {'cmd': ['printf', '%s', '${PW}']})
print(json.dumps({'a': os.environ['PW']}))
print('{ stays }')
''', PW=secret)
        self.assertNotIn('private-key', log)
        self.assertIn('{ stays }', log)

    def test_masks_a_secret_that_the_output_declares(self):
        log = self._log('''
cmd.run_with_output(state, {'cmd': ['sh', '-c', 'echo "::add-mask::$PW"; echo "is $PW"'],
                            'replace_vars': False})
''', PW='s3cret')
        self.assertNotIn('s3cret', log)
        self.assertIn('is ***', log)

    def test_masks_in_the_workers_and_after_them(self):
        log = self._log('''
def work(state, name):
    state = run_state.set_secret(state, 'found-in-' + name)
    logging.info('worker %s known-before found-in-%s', name, name)
    return state

state = run_state.set_secret(state, 'known-before')
for s in dir_exec.run(2, [{'rank': 0, 'path': 'a', 'n': 'a'}, {'rank': 0, 'path': 'b', 'n': 'b'}],
                      lambda_work, (state,)):
    state = run_state.combine_secrets(state, s)
logging.info('parent found-in-a found-in-b')
'''.replace('for s in dir_exec', '''def lambda_work(state, d):
    return work(state, d['n'])

for s in dir_exec'''))
        self.assertNotIn('known-before', log)
        self.assertNotIn('found-in', log)
        self.assertIn('parent *** ***', log)


if __name__ == '__main__':
    unittest.main()
