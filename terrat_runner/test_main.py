import unittest

import main


class SetEnvContextTest(unittest.TestCase):
    def test_sets_each_value_as_a_string(self):
        env = {}
        main.set_env_context(env, {'VARIABLES_CONTEXT': '{"A": "a", "N": 1}'}, 'VARIABLES_CONTEXT')
        self.assertEqual(env, {'A': 'a', 'N': '1'})

    def test_ignores_an_absent_context(self):
        env = {}
        main.set_env_context(env, {}, 'VARIABLES_CONTEXT')
        self.assertEqual(env, {})

    def test_logs_only_the_name_of_a_context_that_does_not_parse(self):
        env = {}
        with self.assertLogs(level='ERROR') as logs:
            main.set_env_context(env, {'SECRETS_CONTEXT': '{"PW": "s3cret",}'}, 'SECRETS_CONTEXT')

        self.assertEqual(env, {})
        self.assertIn('SECRETS_CONTEXT', '\n'.join(logs.output))
        self.assertNotIn('s3cret', '\n'.join(logs.output))


if __name__ == '__main__':
    unittest.main()
