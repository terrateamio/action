import json
import logging
import os
import tempfile

import api
import cmd
import repo_config as rc


class TreeOutputError(Exception):
    # The tree builder output does not match the contract the server accepts.
    pass


def _json_type(value):
    # Name the decoded JSON value the way the error messages do.
    if value is None:
        return 'null'
    elif isinstance(value, bool):
        return 'boolean'
    elif isinstance(value, (int, float)):
        return 'number'
    elif isinstance(value, str):
        return 'string'
    elif isinstance(value, list):
        return 'array'
    else:
        return 'object'


def _entries_and_partial(raw):
    # A bare array is a complete tree.  The object form names its entries in
    # "files" and may flag the tree partial.  Unknown top level keys, such as
    # "generator", are ignored.
    if isinstance(raw, list):
        return (raw, False)
    elif isinstance(raw, dict):
        if 'files' not in raw:
            raise TreeOutputError(
                'tree builder output: "files" is required in the object form')

        files = raw['files']
        if not isinstance(files, list):
            raise TreeOutputError(
                'tree builder output: "files" must be an array, not %s'
                % _json_type(files))

        partial = raw.get('partial')
        if partial is not None and not isinstance(partial, bool):
            raise TreeOutputError(
                'tree builder output: "partial" must be a boolean, not %s'
                % _json_type(partial))

        return (files, bool(partial))
    else:
        raise TreeOutputError(
            'tree builder output: the top level must be an array of entries or'
            ' an object, not %s' % _json_type(raw))


def _check_entry(index, entry):
    # One entry must name a "path" and may carry a "changed" flag and an "id".
    # Every message names the offending field or the 0-based index.
    if not isinstance(entry, dict):
        raise TreeOutputError(
            'tree builder output: entry %d must be an object, not %s'
            % (index, _json_type(entry)))

    if 'path' not in entry:
        raise TreeOutputError(
            'tree builder output: entry %d "path" is required' % index)

    path = entry['path']
    if not isinstance(path, str):
        raise TreeOutputError(
            'tree builder output: entry %d "path" must be a string, not %s'
            % (index, _json_type(path)))

    changed = entry.get('changed')
    if changed is not None and not isinstance(changed, bool):
        raise TreeOutputError(
            'tree builder output: entry %d "changed" must be a boolean or null, not %s'
            % (index, _json_type(changed)))

    entry_id = entry.get('id')
    if entry_id is not None and not isinstance(entry_id, str):
        raise TreeOutputError(
            'tree builder output: entry %d "id" must be a string or null, not %s'
            % (index, _json_type(entry_id)))


def _null_id_path(entries):
    # A null "id" is a delete marker, and only a partial tree may carry one.
    # Read the raw entries, before _remove_none in _cleanup erases the marker.
    for entry in entries:
        if 'id' in entry and entry['id'] is None:
            return entry['path']

    return None


def tree_answer(root, raw):
    # The answer of one builder script, ready to put.  A null "id" outside a
    # partial tree is an error, because only a partial tree may name a path to
    # delete.  The "partial" key is stated only when the tree is partial, so an
    # older server never sees it on a complete tree.  The path of a null "id"
    # error is the path as printed, before _cleanup strips its prefixes.
    (entries, partial) = _entries_and_partial(raw)

    for (index, entry) in enumerate(entries):
        _check_entry(index, entry)

    if not partial:
        null_id_path = _null_id_path(entries)
        if null_id_path is not None:
            raise TreeOutputError(
                '%s: id is null, so the output must be the object form with'
                ' "partial": true' % null_id_path)

    answer = {'files': _cleanup(root, entries)}
    if partial:
        answer['partial'] = True

    return answer


def _put_tree(state, stdout):
    root = state.env.get('TERRATEAM_ROOT')
    if root is None:
        logging.error('TERRATEAM_ROOT is not in the environment')
        api.work_manifest_put(state, json={'msg': "'TERRATEAM_ROOT'"})
        return

    try:
        raw = json.loads(stdout)
    except json.JSONDecodeError as exn:
        logging.exception('Failed to decode JSON')
        api.work_manifest_put(state, json={'msg': exn.msg})
        return

    try:
        answer = tree_answer(root, raw)
    except TreeOutputError as exn:
        logging.exception('Invalid tree builder output')
        api.work_manifest_put(state, json={'msg': str(exn)})
        return

    api.work_manifest_put(state, json=answer)


def _cleanup_path(terrateam_root, path):
    if path.startswith(terrateam_root):
        return path[len(terrateam_root):]
    elif path.startswith('./'):
        return path[len('./'):]
    elif path.startswith('/'):
        return path[1:]
    else:
        return path


def _remove_none(d):
    keys = list(d.keys())
    for k in keys:
        if d[k] is None:
            d.pop(k)

    return d


# Clean up some common ways building a tree might be done wrong.  In particular:
#
# 1. Trees should not start with any absolute path, such as $TERRATEAM_ROOT
#
# 2. Trees should not start with any relative paths, like ./
def _cleanup(terrateam_root, files):
    return [
        # Remove any None's because, depending on how old the server is, it may
        # reject trees with the "id" key.  Older versions of the server are not
        # as accepting of extra keys.
        _remove_none(
            {
                'path': _cleanup_path(terrateam_root, v['path']),
                'changed': v.get('changed'),
                'id': v.get('id')
            })
            for v in files]


def run(state):
    tree_builder = rc.get_tree_builder(state.repo_config)

    if not tree_builder['enabled']:
        raise Exception('Impossible')

    with tempfile.TemporaryDirectory() as tmpdir:
        script = tree_builder['script']

        if not script.startswith('#!'):
            script = '#! /usr/bin/env bash\n\n' + script

        script_path = os.path.join(tmpdir, 'tree-builder')

        with open(script_path, 'w') as f:
            f.write(script)

        os.chmod(script_path, 0o005)

        try:
            env = dict(state.env)
            (proc, stdout, stderr) = cmd.run_with_output(
                state,
                {
                    'cmd': [script_path],
                    'cwd': tmpdir,
                    'env': env,
                })
            if proc.returncode == 0:
                _put_tree(state, stdout)
            else:
                api.work_manifest_put(state, json={'msg': '\n'.join([stderr, stdout])})
        except Exception as exn:
            logging.exception('Unknown failure')
            api.work_manifest_put(state, json={'msg': str(exn)})
