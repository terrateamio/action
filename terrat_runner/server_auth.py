import base64
import json
import logging
import time
import urllib.parse

import requests_retry

# A server on Cloud Run with IAM authentication rejects a request that does not
# carry a Google ID token.  Cloud Run reads the ID token from
# X-Serverless-Authorization and passes Authorization through to the server,
# which still authenticates the runner with the work token.
MODE_VAR = 'TERRATEAM_CLOUD_RUN_ID_TOKEN'
AUDIENCE_VAR = 'TERRATEAM_CLOUD_RUN_AUDIENCE'
PROVIDER_VAR = 'TERRATEAM_CLOUD_RUN_WORKLOAD_IDENTITY_PROVIDER'
SERVICE_ACCOUNT_VAR = 'TERRATEAM_CLOUD_RUN_SERVICE_ACCOUNT'

MODE_METADATA = 'metadata'
MODE_GITHUB_OIDC = 'github-oidc'
MODES = (MODE_METADATA, MODE_GITHUB_OIDC)

HEADER = 'X-Serverless-Authorization'

DEFAULT_METADATA_HOST = 'metadata.google.internal'
REQUEST_URL_VAR = 'ACTIONS_ID_TOKEN_REQUEST_URL'
REQUEST_TOKEN_VAR = 'ACTIONS_ID_TOKEN_REQUEST_TOKEN'

# A token that expires within this many seconds is fetched again, so that a
# request does not reach Cloud Run with a token that expired in transit.
REFRESH_MARGIN = 300


class Error(Exception):
    pass


_config = None
_token = None
_expires_at = 0


def configure(env, api_base_url):
    global _config, _token, _expires_at
    _config = None
    _token = None
    _expires_at = 0

    mode = env.get(MODE_VAR, '').strip()
    if not mode:
        return

    if mode not in MODES:
        raise Error('{} must be one of {}, got {!r}'.format(MODE_VAR, ', '.join(MODES), mode))

    config = {
        'mode': mode,
        'audience': env.get(AUDIENCE_VAR, '').strip() or api_base_url,
        'metadata_host': env.get('GCE_METADATA_HOST', '').strip() or DEFAULT_METADATA_HOST,
    }

    if mode == MODE_GITHUB_OIDC:
        for var in (PROVIDER_VAR, SERVICE_ACCOUNT_VAR, REQUEST_URL_VAR, REQUEST_TOKEN_VAR):
            if not env.get(var, '').strip():
                raise Error('{}={} requires {}'.format(MODE_VAR, mode, var))
        config['provider'] = env[PROVIDER_VAR].strip()
        config['service_account'] = env[SERVICE_ACCOUNT_VAR].strip()
        config['request_url'] = env[REQUEST_URL_VAR]
        config['request_token'] = env[REQUEST_TOKEN_VAR]

    logging.info('CLOUD_RUN_ID_TOKEN : mode=%s : audience=%s', mode, config['audience'])
    _config = config


def enabled():
    return _config is not None


def headers():
    if _config is None:
        return {}

    return {HEADER: 'Bearer ' + _id_token()}


def _id_token():
    global _token, _expires_at
    if _token is None or time.time() >= _expires_at - REFRESH_MARGIN:
        if _config['mode'] == MODE_METADATA:
            token = _metadata_id_token(_config)
        else:
            token = _github_oidc_id_token(_config)
        _token = token
        _expires_at = _expiry(token)

    return _token


# A token whose expiry cannot be read gets expiry 0, so it is fetched again on
# every request.
def _expiry(token):
    try:
        payload = token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        return int(json.loads(base64.urlsafe_b64decode(payload))['exp'])
    except Exception:
        return 0


def _check(ret, what):
    if ret.status_code != 200:
        raise Error('{} : {} : {}'.format(what, ret.status_code, ret.text))
    return ret


def _metadata_id_token(config):
    url = 'http://{}/computeMetadata/v1/instance/service-accounts/default/identity'.format(
        config['metadata_host'])
    ret = requests_retry.get(url,
                             headers={'Metadata-Flavor': 'Google'},
                             params={'audience': config['audience'], 'format': 'full'})
    return _check(ret, 'CLOUD_RUN_ID_TOKEN : metadata').text.strip()


def _github_oidc_id_token(config):
    provider_audience = 'https://iam.googleapis.com/' + config['provider']
    ret = requests_retry.get(config['request_url'],
                             headers={'authorization': 'bearer ' + config['request_token']},
                             params={'audience': provider_audience})
    web_identity_token = _check(ret, 'CLOUD_RUN_ID_TOKEN : github oidc').json()['value']

    ret = requests_retry.post('https://sts.googleapis.com/v1/token',
                              headers={'Accept': 'application/json'},
                              json={
                                  'audience': '//iam.googleapis.com/' + config['provider'],
                                  'grantType': 'urn:ietf:params:oauth:grant-type:token-exchange',
                                  'requestedTokenType': 'urn:ietf:params:oauth:token-type:access_token',
                                  'scope': 'https://www.googleapis.com/auth/cloud-platform',
                                  'subjectTokenType': 'urn:ietf:params:oauth:token-type:jwt',
                                  'subjectToken': web_identity_token,
                              })
    access_token = _check(ret, 'CLOUD_RUN_ID_TOKEN : sts').json()['access_token']

    url = ('https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/'
           '{}:generateIdToken').format(urllib.parse.quote(config['service_account']))
    ret = requests_retry.post(url,
                              headers={'Authorization': 'Bearer ' + access_token,
                                       'Accept': 'application/json'},
                              json={'audience': config['audience'], 'includeEmail': True})
    return _check(ret, 'CLOUD_RUN_ID_TOKEN : generateIdToken').json()['token']

