import unittest

import registry_token

WM = {
    'capabilities': ['tenv', 'registry'],
    'registry_token': {'env_name': 'TF_TOKEN_sg_example_com', 'token': 'sgr_run'},
}


class SetEnvTest(unittest.TestCase):
    def test_sets_the_variable_with_the_capability(self):
        env = {'A': '1'}
        self.assertEqual(registry_token.set_env(env, WM), 'sgr_run')
        self.assertEqual(env, {'A': '1', 'TF_TOKEN_sg_example_com': 'sgr_run'})

    def test_needs_the_capability(self):
        env = {}
        wm = dict(WM, capabilities=['tenv'])
        self.assertIsNone(registry_token.set_env(env, wm))
        self.assertEqual(env, {})

    def test_needs_a_token(self):
        env = {}
        self.assertIsNone(registry_token.set_env(env, {'capabilities': ['registry']}))
        self.assertEqual(env, {})

    def test_the_environment_wins(self):
        env = {'TF_TOKEN_sg_example_com': 'customer'}
        self.assertIsNone(registry_token.set_env(env, WM))
        self.assertEqual(env, {'TF_TOKEN_sg_example_com': 'customer'})


if __name__ == '__main__':
    unittest.main()
