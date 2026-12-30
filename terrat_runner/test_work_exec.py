import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import run_state
import work_exec
from runtime.github_actions import runtime as github_actions


class RunTest(unittest.TestCase):
    def _run(self, tmpdir):
        """A run with one dirspace, whose output declares one secret and shows
        it with one that the run knows.  Returns the secrets that the post
        hooks know, the results file that they read, and the upload."""
        runtime = github_actions.Runtime()
        state = run_state.create(
            'u', 't', {}, 2, runtime, {}, 'sha',
            {'changed_dirspaces': [{'path': 'dir', 'workspace': 'default', 'rank': 0}]},
            'w', tmpdir)._replace(tmpdir=tmpdir, secrets=set(['known']))
        step = {'step': 'run', 'payload': {'text': '::add-mask::declared\nknown declared'}}
        seen = {}

        def post_hooks(state, _hooks):
            seen['secrets'] = state.secrets
            with open(state.env['TERRATEAM_RESULTS_FILE']) as f:
                seen['file'] = json.load(f)
            return state

        with mock.patch.object(runtime, 'set_secret'), \
             mock.patch.object(work_exec, 'set_engine_env'), \
             mock.patch.object(work_exec, 'convert_engine'), \
             mock.patch.object(work_exec, 'rc'), \
             mock.patch.object(work_exec.hooks, 'run_pre_hooks', side_effect=lambda s, _h: s), \
             mock.patch.object(work_exec.hooks, 'run_post_hooks', side_effect=post_hooks), \
             mock.patch.object(work_exec.dir_exec, 'run',
                               return_value=[(state, {'outputs': [step]})]), \
             mock.patch.object(work_exec.results_compat, 'transform', side_effect=lambda _s, r: r), \
             mock.patch.object(work_exec.api, 'work_manifest_put',
                               return_value=SimpleNamespace(status_code=200)) as put:
            work_exec._run(state, SimpleNamespace(
                pre_hooks=lambda _s: [], post_hooks=lambda _s: [], exec=None))

        seen['upload'] = put.call_args[1]['json']
        return seen

    def test_masks_the_upload_and_not_the_results_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            seen = self._run(tmpdir)

        self.assertEqual(seen['secrets'], set(['known', 'declared']))
        self.assertEqual(seen['file']['steps'][0]['payload']['text'],
                         '::add-mask::declared\nknown declared')
        self.assertEqual(seen['upload']['steps'][0]['payload']['text'],
                         '::add-mask::***\n*** ***')


if __name__ == '__main__':
    unittest.main()
