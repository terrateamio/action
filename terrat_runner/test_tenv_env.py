import unittest

import main

REMOTE = 'https://host/api/v1/tenv/wm-1'


class TenvEnvTest(unittest.TestCase):
    def test_mirror_capability_routes_all_three_tools(self):
        expected = {'TERRATEAM_TENV_SERVER_SUPPORT': 'true'}
        for prefix in ('TFENV', 'TOFUENV', 'TG'):
            expected[prefix + '_REMOTE'] = REMOTE
            expected[prefix + '_LIST_URL'] = REMOTE
            expected[prefix + '_LIST_MODE'] = 'html'
            expected[prefix + '_INSTALL_MODE'] = 'direct'
        self.assertEqual(main.tenv_env(['tenv', 'tenv-mirror'], REMOTE), expected)

    def test_tenv_capability_keeps_the_proxy_variables(self):
        self.assertEqual(
            main.tenv_env(['tenv'], REMOTE),
            {
                'TERRATEAM_TENV_SERVER_SUPPORT': 'true',
                'TOFUENV_LIST_MODE': 'api',
                'TG_LIST_MODE': 'api',
                'TOFUENV_LIST_URL': REMOTE + '/opentofu/opentofu/releases',
                'TG_LIST_URL': REMOTE + '/gruntwork-io/terragrunt/releases',
                'TOFUENV_REMOTE': REMOTE,
                'TG_REMOTE': REMOTE,
            })

    def test_no_capability_sets_nothing(self):
        self.assertEqual(main.tenv_env([], REMOTE), {})


if __name__ == '__main__':
    unittest.main()
