import json
import logging
import unittest
from types import SimpleNamespace
from unittest import mock

import work_build_tree


NULL_ID_MSG = (
    'a: id is null, so the output must be the object form with "partial": true')


def _state(env=None):
    if env is None:
        env = {'TERRATEAM_ROOT': '/work'}

    return SimpleNamespace(
        repo_config={'tree_builder': {'enabled': True, 'script': 'x'}},
        env=env)


class RunTest(unittest.TestCase):
    def setUp(self):
        # Keep the failure arms quiet; the tests assert on the PUT bodies.
        logging.disable(logging.CRITICAL)

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def _put(self, stdout, returncode=0, stderr='', env=None):
        state = _state(env)
        with mock.patch('work_build_tree.cmd.run_with_output') as run, \
             mock.patch('work_build_tree.api.work_manifest_put') as put:
            run.return_value = (
                SimpleNamespace(returncode=returncode),
                stdout,
                stderr)
            work_build_tree.run(state)

        return put.call_args[1]['json']


class CompleteTreeTest(RunTest):
    def test_bare_array_puts_no_partial_key(self):
        body = self._put('[{"path": "a", "id": "1"}]')

        self.assertEqual(body, {'files': [{'path': 'a', 'id': '1'}]})
        self.assertNotIn('partial', body)

    def test_object_with_unknown_top_level_key_ignores_it(self):
        body = self._put('{"files": [{"path": "a"}], "generator": 1}')

        self.assertEqual(body, {'files': [{'path': 'a'}]})
        self.assertNotIn('partial', body)

    def test_object_without_partial_puts_no_partial_key(self):
        body = self._put('{"files": [{"path": "a"}]}')

        self.assertEqual(body, {'files': [{'path': 'a'}]})
        self.assertNotIn('partial', body)

    def test_object_with_partial_false_puts_no_partial_key(self):
        body = self._put('{"files": [{"path": "a"}], "partial": false}')

        self.assertEqual(body, {'files': [{'path': 'a'}]})
        self.assertNotIn('partial', body)


class PartialTreeTest(RunTest):
    def test_partial_tree_keeps_delete_marker_as_entry_without_id(self):
        body = self._put('{"files": [{"path": "a", "id": null}], "partial": true}')

        self.assertEqual(body, {'files': [{'path': 'a'}], 'partial': True})

    def test_partial_tree_with_no_entries(self):
        body = self._put('{"files": [], "partial": true}')

        self.assertEqual(body, {'files': [], 'partial': True})


class NullIdOutsidePartialTest(RunTest):
    def test_null_id_in_bare_array_fails(self):
        body = self._put('[{"path": "a", "id": null}]')

        self.assertEqual(body, {'msg': NULL_ID_MSG})
        self.assertNotIn('Traceback', str(body))

    def test_null_id_without_partial_fails(self):
        body = self._put('{"files": [{"path": "a", "id": null}]}')

        self.assertEqual(body, {'msg': NULL_ID_MSG})
        self.assertNotIn('Traceback', str(body))

    def test_null_id_with_partial_false_fails(self):
        body = self._put('{"files": [{"path": "a", "id": null}], "partial": false}')

        self.assertEqual(body, {'msg': NULL_ID_MSG})
        self.assertNotIn('Traceback', str(body))

    def test_null_id_error_path_is_as_printed_not_cleaned(self):
        body = self._put('[{"path": "/work/a", "id": null}]')

        self.assertEqual(
            body,
            {'msg': (
                '/work/a: id is null, so the output must be the object form'
                ' with "partial": true')})
        self.assertNotIn('Traceback', str(body))


class MalformedOutputTest(RunTest):
    def test_malformed_output_names_the_field(self):
        cases = [
            ('{"files": 5}',
             'tree builder output: "files" must be an array, not number'),
            ('{"files": [{"path": 5}]}',
             'tree builder output: entry 0 "path" must be a string, not number'),
            ('{"partial": true}',
             'tree builder output: "files" is required in the object form'),
            ('"5"',
             'tree builder output: the top level must be an array of entries'
             ' or an object, not string'),
        ]
        for (text, msg) in cases:
            with self.subTest(text=text):
                body = self._put(text)

                self.assertEqual(body, {'msg': msg})
                self.assertNotIn('Traceback', str(body))


class RunLevelFailureTest(RunTest):
    def test_non_json_stdout_puts_the_decode_message(self):
        try:
            json.loads('not json')
        except json.JSONDecodeError as exn:
            msg = exn.msg

        body = self._put('not json')

        self.assertEqual(body, {'msg': msg})
        self.assertNotIn('Traceback', str(body))

    def test_non_zero_exit_puts_stderr_then_stdout(self):
        body = self._put('some stdout', returncode=1, stderr='some stderr')

        self.assertEqual(body, {'msg': 'some stderr\nsome stdout'})
        self.assertNotIn('Traceback', str(body))

    def test_missing_terrateam_root_puts_the_failure_message(self):
        body = self._put('[{"path": "a"}]', env={})

        self.assertEqual(body, {'msg': "'TERRATEAM_ROOT'"})
        self.assertNotIn('Traceback', str(body))


class PathCleanupTest(RunTest):
    def test_cleanup_strips_prefixes_and_drops_nulls(self):
        body = self._put(
            '{"files": ['
            '{"path": "/work/a", "changed": null},'
            '{"path": "./b"},'
            '{"path": "/c"},'
            '{"path": "d", "id": null}], "partial": true}')

        self.assertEqual(
            body,
            {'files': [
                {'path': '/a'},
                {'path': 'b'},
                {'path': 'c'},
                {'path': 'd'},
            ],
             'partial': True})


if __name__ == '__main__':
    unittest.main()
