from datetime import datetime
import json
import logging
import os
import subprocess

import cmd
import infracost
import retry
import run_state
import workflow


INFRACOST_API_KEY = 'INFRACOST_API_KEY'
INFRACOST_CURRENCY = 'INFRACOST_CURRENCY'
INFRACOST_CONFIG_FILE = 'INFRACOST_CONFIG_FILE'

TRIES = 3
INITIAL_SLEEP = 2
BACKOFF = 1.5


def _retry_test(c, ret):
    proc, stdout, stderr = ret
    logging.debug('INFRACOST : RETRY_TEST : %r', c)
    return (proc.returncode == 0 and 'level=error' not in stdout and 'level=error' not in stderr)


def _run_retry(state, c):
    proc, stdout, stderr = retry.run(
        lambda: cmd.run_with_output(state, {'cmd': c}),
        retry.finite_tries(TRIES, lambda ret: _retry_test(c, ret)),
        retry.betwixt_sleep_with_backoff(INITIAL_SLEEP, BACKOFF))

    if proc.returncode != 0:
        raise subprocess.CalledProcessError(returncode=proc.returncode, cmd=c, output=stdout)

    return stdout


def _checkout_base(state):
    current_branch = subprocess.check_output(['git', 'branch', '--show-current'],
                                             cwd=state.working_dir)
    logging.info('INFRACOST : SETUP: current_branch=%s', current_branch)

    # If there is no branch because we're on a detached HEAD then make a branch
    # that we will use to switch back to.
    if current_branch == b'':
        current_branch = datetime.now().strftime('terrateam-cost-estimation-%Y%m%d_%H%M%S')
        subprocess.check_call(['git', 'checkout', '-b', current_branch])

    subprocess.check_call(['git', 'branch'], cwd=state.working_dir)
    # If they made any changes to the repo, stash it for now
    subprocess.call(['git', 'stash', 'push'])
    subprocess.check_call(['git', 'checkout', state.work_manifest['base_ref'], '--'],
                          cwd=state.working_dir)
    return current_branch.strip()


def _configure_infracost(state, config):
    env = state.env
    if INFRACOST_API_KEY in env:
        logging.info('INFRACOST : SETUP : PUBLIC_ENDPOINT')
        _run_retry(state,
                   ['infracost',
                    'configure',
                    'set',
                    'api_key',
                    env[INFRACOST_API_KEY].strip()])
    else:
        logging.info('INFRACOST : SETUP : SELF_HOSTED_ENDPOINT')
        _run_retry(state,
                   ['infracost',
                    'configure',
                    'set',
                    'pricing_api_endpoint',
                    state.api_base_url + '/infracost'])
        _run_retry(state,
                   ['infracost',
                    'configure',
                    'set',
                    'api_key',
                    state.work_token])

    _run_retry(state,
               ['infracost',
                'configure',
                'set',
                'currency',
                env.get(INFRACOST_CURRENCY, config['currency'])])


def _resolve_config_file(state, infracost_dir, dirspaces):
    # A user-provided Infracost config file takes precedence over the one
    # Terrateam generates.  It is set via the INFRACOST_CONFIG_FILE environment
    # variable (e.g. from an `env` hook).  The path may be absolute or relative
    # to the working directory.
    config_file = state.env.get(INFRACOST_CONFIG_FILE)
    if config_file:
        path = (config_file if os.path.isabs(config_file)
                else os.path.join(state.working_dir, config_file))
        if os.path.exists(path):
            logging.info('INFRACOST : CUSTOM_CONFIG_FILE : %s', path)
            return path
        # The custom config file may not exist on every ref we run against.
        # Notably, the base branch is checked out to compute the "before" cost,
        # and a config file added in a pull request will not exist there yet.
        # Fall back to the generated config so cost estimation still runs.
        logging.warning(
            'INFRACOST : CUSTOM_CONFIG_FILE_NOT_FOUND : %s : '
            'falling back to generated config', path)

    infracost_config_yml = os.path.join(infracost_dir, 'config.yml')
    infracost.create_infracost_yml(infracost_config_yml, dirspaces)
    return infracost_config_yml


def _create_base_infracost(state, infracost_dir, infracost_json):
    current_branch = _checkout_base(state)
    try:
        infracost_config_yml = _resolve_config_file(
            state, infracost_dir, state.work_manifest['base_dirspaces'])

        _run_retry(state,
                   ['infracost',
                    'breakdown',
                    '--config-file={}'.format(infracost_config_yml),
                    '--format=json',
                    '--out-file={}'.format(infracost_json)])

    finally:
        subprocess.check_call(['git', 'checkout', current_branch, '--'], cwd=state.working_dir)
        subprocess.call(['git', 'stash', 'pop'])


def _make_path_relative(base, path):
    if path == base:
        return '.'
    else:
        return path.removeprefix(base + '/')


def run(state, config):
    infracost_dir = os.path.join(state.tmpdir, 'infracost')
    os.makedirs(infracost_dir, exist_ok=True)

    prev_infracost = os.path.join(infracost_dir, 'infracost-prev.json')
    curr_infracost = os.path.join(infracost_dir, 'infracost.json')
    diff_infracost = os.path.join(infracost_dir, 'infracost-diff.json')

    try:
        logging.info('INFRACOST : SETUP')
        state = run_state.set_secret(state, state.env.get(INFRACOST_API_KEY, '').strip())
        _configure_infracost(state, config)

        _create_base_infracost(state, infracost_dir, prev_infracost)

        infracost_config_yml = _resolve_config_file(
            state, infracost_dir, state.work_manifest['dirspaces'])

        logging.info('INFRACOST : CONFIG')

        with open(infracost_config_yml, 'r') as f:
            logging.info('%s', f.read())

        output = _run_retry(state,
                            ['infracost',
                             'breakdown',
                             '--config-file={}'.format(infracost_config_yml),
                             '--format=json',
                             '--out-file={}'.format(curr_infracost)])

        _run_retry(state,
                   ['infracost',
                    'diff',
                    '--format=json',
                    '--path={}'.format(curr_infracost),
                    '--compare-to={}'.format(prev_infracost),
                    '--out-file={}'.format(diff_infracost)])

        if 'level=error' not in output:
            with open(diff_infracost) as f:
                diff = json.load(f)

            logging.info('INFRACOST : DIFF')
            if (not config.get('log_output', True)
                    or state.env.get('TERRATEAM_INFRACOST_COMPACT_LOG', '').lower() in ('1', 'true')):
                logging.info('INFRACOST : DIFF : projects=%d prev=$%s curr=$%s diff=$%s',
                             len(diff.get('projects', [])),
                             diff.get('pastTotalMonthlyCost', '0'),
                             diff.get('totalMonthlyCost', '0'),
                             diff.get('diffTotalMonthlyCost', '0'))
            else:
                logging.info('%s', json.dumps(diff, indent=2))

            try:
                dirspaces = [
                    {
                        'dir': _make_path_relative(state.working_dir, p['metadata']['path']),
                        # A user-provided config file may not set a Terraform
                        # workspace on each project, in which case Infracost
                        # omits terraformWorkspace from the metadata.
                        'workspace': p['metadata'].get('terraformWorkspace', 'default'),
                        'prev_monthly_cost': infracost.convert_cost(p['pastBreakdown']['totalMonthlyCost']),
                        'total_monthly_cost': infracost.convert_cost(p['breakdown']['totalMonthlyCost']),
                        'diff_monthly_cost': infracost.convert_cost(p['diff']['totalMonthlyCost'])
                    }
                    for p in diff['projects']
                ]

                payload = {
                    'summary': {
                        'prev_monthly_cost': infracost.convert_cost(diff['pastTotalMonthlyCost']),
                        'total_monthly_cost': infracost.convert_cost(diff['totalMonthlyCost']),
                        'diff_monthly_cost': infracost.convert_cost(diff['diffTotalMonthlyCost']),
                    },
                    'currency': diff['currency'],
                    'dirspaces': dirspaces
                }

                return workflow.make(payload=payload,
                                     state=state,
                                     step='tf/cost-estimation',
                                     success=True)
            except Exception as exn:
                return workflow.make(payload={'text': str(exn)},
                                     state=state,
                                     step='tf/cost-estimation',
                                     success=False)
        else:
            return workflow.make(payload={'text': output},
                                 state=state,
                                 step='tf/cost-estimation',
                                 success=False)

    except subprocess.CalledProcessError as exn:
        logging.exception('INFRACOST : ERROR')
        logging.error('%s', exn.stdout)

        if exn.stdout is None:
            text = 'See action output'
        else:
            text = exn.stdout

        return workflow.make(payload={'text': text},
                             state=state,
                             step='tf/cost-estimation',
                             success=False)
