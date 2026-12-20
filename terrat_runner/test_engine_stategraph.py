import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import engine_stategraph
import workflow_step_apply
import workflow_step_plan

REFUSAL = {
    'kind': 'failure',
    'reason': {'kind': 'tx_conflict', 'conflicting_tx_ids': ['t1']},
}


class ResultFileTest(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmpdir = self._tmpdir.name
        self.path = os.path.join(self.tmpdir, engine_stategraph.RESULT_FILE)

    def tearDown(self):
        self._tmpdir.cleanup()

    def _state(self, env=None):
        return SimpleNamespace(
            engine=engine_stategraph.make(),
            env={'TERRATEAM_TMPDIR': self.tmpdir} if env is None else env,
            path='.',
            workspace='default',
        )

    def _run_plan(self, state, returncode, writes=None):
        def run(_state, config):
            if writes is not None:
                with open(config['env']['STATEGRAPH_RESULT_FILE'], 'w') as f:
                    f.write(writes)
            return (SimpleNamespace(returncode=returncode), 'out', 'err')

        with mock.patch('engine_stategraph.cmd.run_with_output', side_effect=run) as m:
            result = workflow_step_plan.run(state, {})
        return (result, m.call_args[0][1])

    def test_plan_names_the_result_file(self):
        (_result, config) = self._run_plan(self._state(), 1)

        self.assertEqual(config['env'], {'STATEGRAPH_RESULT_FILE': self.path})

    def test_failed_plan_carries_the_run_result(self):
        (result, _config) = self._run_plan(self._state(), 1, writes=json.dumps(REFUSAL))

        self.assertFalse(result.success)
        self.assertEqual(result.payload['stategraph_result'], REFUSAL)
        self.assertEqual(result.payload['text'], 'err\nout')

    def test_failed_plan_without_a_result_file_keeps_the_text_payload(self):
        (result, _config) = self._run_plan(self._state(), 1)

        self.assertNotIn('stategraph_result', result.payload)

    def test_unreadable_result_file_is_ignored(self):
        (result, _config) = self._run_plan(self._state(), 1, writes='not json')

        self.assertNotIn('stategraph_result', result.payload)

    def test_result_file_of_an_earlier_run_is_removed(self):
        with open(self.path, 'w') as f:
            f.write(json.dumps(REFUSAL))

        (result, _config) = self._run_plan(self._state(), 1)

        self.assertNotIn('stategraph_result', result.payload)

    def test_no_tmpdir_sets_no_result_file(self):
        (result, config) = self._run_plan(self._state(env={}), 1)

        self.assertEqual(config['env'], {})
        self.assertNotIn('stategraph_result', result.payload)

    def test_failed_apply_carries_the_run_result(self):
        state = self._state(env={
            'TERRATEAM_TMPDIR': self.tmpdir,
            'TERRATEAM_PLAN_FILE': os.path.join(self.tmpdir, 'plan'),
        })
        state.api_base_url = 'https://api.example.com'
        state.work_token = 'token'

        def run(_state, config):
            with open(config['env']['STATEGRAPH_RESULT_FILE'], 'w') as f:
                f.write(json.dumps(REFUSAL))
            return (SimpleNamespace(returncode=1), 'out', 'err')

        with mock.patch('engine_stategraph.cmd.run_with_output', side_effect=run), \
             mock.patch('workflow_step_apply._load_plan') as load_plan:
            load_plan.return_value = (True, None, True)
            result = workflow_step_apply.run(state, {})

        self.assertFalse(result.success)
        self.assertEqual(result.payload['stategraph_result'], REFUSAL)


if __name__ == '__main__':
    unittest.main()
