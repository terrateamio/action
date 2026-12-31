import unittest
from types import SimpleNamespace
from unittest import mock

import engine_tf
import run_state
import workflow
import workflow_step


class PrepareBeforeFirstStepTest(unittest.TestCase):
    def test_tf_engine_runs_locked_version_before_first_step(self):
        calls = []

        def run_with_output(_state, config):
            calls.append(config['cmd'])
            return (SimpleNamespace(returncode=0), '', '')

        def probe(state, config):
            calls.append('probe')
            return workflow.make(payload={}, state=state, step='probe', success=True)

        engine = engine_tf.make(override_tf_cmd='terraform')
        runtime = SimpleNamespace(steps=lambda: {'probe': probe})
        state = run_state.create(
            api_base_url='http://example.invalid',
            api_token='',
            repo_config={},
            result_version=1,
            runtime=runtime,
            env={},
            sha='0' * 40,
            work_manifest={},
            work_token='',
            working_dir='/tmp')
        state = state._replace(engine=engine)

        with mock.patch('cmd.run_with_output', side_effect=run_with_output):
            result = workflow_step.run_steps(state, {'type': 'dirspace'}, [{'type': 'probe'}])

        self.assertTrue(result.success)
        self.assertEqual(calls[0], ['flock', '/tmp/tf-init.lock', 'terraform', '--version'])
        self.assertEqual(calls[1], 'probe')


if __name__ == '__main__':
    unittest.main()
