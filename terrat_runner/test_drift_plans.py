import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import drift_plans
from runtime.github_actions import workflow_step_drift_create_issue as github
from runtime.gitlab_ci import workflow_step_drift_create_issue as gitlab


OUTPUT_ONLY = '''
Changes to Outputs:
+   extra    = "new"

You can apply this plan to save these new output values to the Terraform
state, without changing any real infrastructure.
'''

OUTPUT_ONLY_CHANGED_OUTSIDE = '''
Note: Objects have changed outside of OpenTofu

OpenTofu detected the following changes made outside of OpenTofu since the
last "tofu apply" which may have affected this plan:

Changes to Outputs:
!   endpoint = "10.0.0.1" -> "10.0.0.2"

You can apply this plan to save these new output values to the OpenTofu
state, without changing any real infrastructure.
'''

MOVED = '''
OpenTofu will perform the following actions:

  # terraform_data.a has moved to terraform_data.b
    resource "terraform_data" "b" {
        id     = "4dd0c908-17b3-e392-5d0e-04c6aa7f67e7"
        # (2 unchanged attributes hidden)
    }

Plan: 0 to add, 0 to change, 0 to destroy.

Changes to Outputs:
!   o = "1" -> "2"

You can apply this plan to save these new output values to the OpenTofu
state, without changing any real infrastructure.
'''

RESOURCE_CHANGE = '''
Terraform will perform the following actions:

  # terraform_data.x will be updated in-place
!   resource "terraform_data" "x" {
!       input = <<-EOT
            You can apply this plan to save these new output values
        EOT
    }

Plan: 0 to add, 1 to change, 0 to destroy.

Changes to Outputs:
+   extra    = "new"
'''


def plan_step(dir_, plan):
    return {
        'step': 'tf/plan',
        'scope': {'type': 'dirspace', 'dir': dir_, 'workspace': 'default'},
        'payload': {'has_changes': True, 'plan': plan},
        'success': True,
    }


class DriftPlansTest(unittest.TestCase):
    def test_is_output_only(self):
        self.assertTrue(drift_plans.is_output_only(OUTPUT_ONLY))
        self.assertFalse(drift_plans.is_output_only(OUTPUT_ONLY_CHANGED_OUTSIDE))
        self.assertFalse(drift_plans.is_output_only(MOVED))
        self.assertFalse(drift_plans.is_output_only(RESOURCE_CHANGE))
        self.assertFalse(drift_plans.is_output_only(''))

    def _dirspaces(self, module, config, plans):
        with tempfile.TemporaryDirectory() as tmpdir:
            results_file = os.path.join(tmpdir, 'results.json')
            with open(results_file, 'w') as f:
                json.dump({'steps': [plan_step(d, p) for d, p in plans]}, f)

            state = SimpleNamespace(
                env={'TERRATEAM_RUN_KIND': 'drift', 'TERRATEAM_RESULTS_FILE': results_file},
                secrets=set(['s3cret']))
            state.runtime = SimpleNamespace(
                extract_secrets=lambda _s: [],
                steps=lambda: {
                    'update_terrateam_github_token':
                    lambda s, c: SimpleNamespace(success=True, state=s)})

            with mock.patch.object(module, 'create_aggregated_issue') as create:
                module.maybe_create_issue(state, config)

            if not create.called:
                return None

            return create.call_args.args[1]

    def _reported(self, module, config, plans):
        dirspaces = self._dirspaces(module, config, plans)
        return dirspaces and [d['dir'] for d in dirspaces]

    def test_masks_the_plan_and_not_the_directory(self):
        for module in [github, gitlab]:
            with self.subTest(module=module.__name__):
                dirspaces = self._dirspaces(module, {}, [('s3cret', '+ tag = "s3cret"')])
                self.assertEqual([(d['dir'], d['plan']) for d in dirspaces],
                                 [('s3cret', '+ tag = "***"')])

    def test_maybe_create_issue(self):
        plans = [('outputs', OUTPUT_ONLY),
                 ('outside', OUTPUT_ONLY_CHANGED_OUTSIDE),
                 ('moved', MOVED),
                 ('resource', RESOURCE_CHANGE)]
        for module in [github, gitlab]:
            with self.subTest(module=module.__name__):
                self.assertEqual(
                    self._reported(module, {}, plans),
                    ['moved', 'outputs', 'outside', 'resource'])
                self.assertEqual(
                    self._reported(module, {'ignore_output_only_plans': True}, plans),
                    ['moved', 'outside', 'resource'])
                self.assertIsNone(
                    self._reported(module, {'ignore_output_only_plans': True}, plans[:1]))


if __name__ == '__main__':
    unittest.main()
