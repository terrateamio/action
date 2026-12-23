import base64
import json
import multiprocessing
import unittest
import unittest.mock

import api
import dir_exec
import requests_retry
import run_state
import server_auth
import work_manifest


def _jwt(exp):
    def enc(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip('=')
    return '{}.{}.sig'.format(enc({'alg': 'RS256'}), enc({'exp': exp}))


def _response(status_code, text='', body=None):
    r = unittest.mock.Mock()
    r.status_code = status_code
    r.text = text
    r.json.return_value = body if body is not None else {}
    return r


def _state():
    return run_state.create(api_base_url='https://sg.example.com',
                            api_token='token-abc',
                            repo_config={},
                            result_version=2,
                            runtime=None,
                            env={},
                            sha='deadbeef',
                            work_manifest={},
                            work_token='wm-123',
                            working_dir='/tmp')


GITHUB_OIDC_ENV = {
    server_auth.MODE_VAR: 'github-oidc',
    server_auth.PROVIDER_VAR: 'projects/1/locations/global/workloadIdentityPools/p/providers/gh',
    server_auth.SERVICE_ACCOUNT_VAR: 'runner@proj.iam.gserviceaccount.com',
    server_auth.REQUEST_URL_VAR: 'https://gh.example.com/oidc',
    server_auth.REQUEST_TOKEN_VAR: 'gh-request-token',
}


def _worker_enabled(_dirspace):
    return server_auth.enabled()


class ServerAuthTest(unittest.TestCase):
    def tearDown(self):
        server_auth.configure({}, 'https://sg.example.com')

    def test_unset_sends_no_header(self):
        server_auth.configure({}, 'https://sg.example.com')
        self.assertFalse(server_auth.enabled())
        self.assertEqual({}, server_auth.headers())
        self.assertEqual({'authorization': 'bearer token-abc'}, api._headers(_state()))

    def test_unknown_mode_is_an_error(self):
        with self.assertRaises(server_auth.Error):
            server_auth.configure({server_auth.MODE_VAR: 'gcloud'}, 'https://sg.example.com')

    def test_github_oidc_requires_provider_and_service_account(self):
        for var in (server_auth.PROVIDER_VAR,
                    server_auth.SERVICE_ACCOUNT_VAR,
                    server_auth.REQUEST_URL_VAR):
            env = dict(GITHUB_OIDC_ENV)
            del env[var]
            with self.assertRaises(server_auth.Error):
                server_auth.configure(env, 'https://sg.example.com')

    def test_metadata_token_is_sent_with_the_work_token(self):
        token = _jwt(4102444800)
        server_auth.configure({server_auth.MODE_VAR: 'metadata'}, 'https://sg.example.com')
        with unittest.mock.patch.object(requests_retry, 'get',
                                        return_value=_response(200, text=token)) as get:
            self.assertEqual({'authorization': 'bearer token-abc',
                              'X-Serverless-Authorization': 'Bearer ' + token},
                             api._headers(_state()))
        self.assertEqual(
            'http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity',
            get.call_args.args[0])
        self.assertEqual({'Metadata-Flavor': 'Google'}, get.call_args.kwargs['headers'])
        self.assertEqual({'audience': 'https://sg.example.com', 'format': 'full'},
                         get.call_args.kwargs['params'])

    def test_default_audience_is_the_origin_of_the_api_base_url(self):
        for api_base_url, audience in (
                ('https://sg-abc.a.run.app/api/github', 'https://sg-abc.a.run.app'),
                ('https://sg.example.com:8443/api/github', 'https://sg.example.com:8443')):
            server_auth.configure({server_auth.MODE_VAR: 'metadata'}, api_base_url)
            with unittest.mock.patch.object(requests_retry, 'get',
                                            return_value=_response(200, text=_jwt(4102444800))) as get:
                server_auth.headers()
            self.assertEqual(audience, get.call_args.kwargs['params']['audience'])

    def test_workers_keep_the_configuration(self):
        method = multiprocessing.get_start_method()
        multiprocessing.set_start_method('spawn', force=True)
        try:
            server_auth.configure({server_auth.MODE_VAR: 'metadata'}, 'https://sg.example.com')
            dirs = [{'rank': 0, 'path': 'a', 'workspace': 'default'}]
            self.assertEqual([True], dir_exec.run(1, dirs, _worker_enabled, ()))
        finally:
            multiprocessing.set_start_method(method, force=True)

    def test_sts_failure_raises(self):
        server_auth.configure(GITHUB_OIDC_ENV, 'https://sg.example.com')
        ret = _response(403)
        ret.content = b'denied'
        with unittest.mock.patch.object(requests_retry, 'get',
                                        return_value=_response(200, body={'value': 'gh-jwt'})), \
             unittest.mock.patch.object(requests_retry, 'post', return_value=ret):
            with self.assertRaisesRegex(server_auth.Error, 'sts : denied'):
                server_auth.headers()

    def test_audience_and_metadata_host_can_be_set(self):
        server_auth.configure({server_auth.MODE_VAR: 'metadata',
                               server_auth.AUDIENCE_VAR: 'https://sg-abc.a.run.app',
                               'GCE_METADATA_HOST': '169.254.169.254'},
                              'https://sg.example.com')
        with unittest.mock.patch.object(requests_retry, 'get',
                                        return_value=_response(200, text=_jwt(4102444800))) as get:
            server_auth.headers()
        self.assertTrue(get.call_args.args[0].startswith('http://169.254.169.254/'))
        self.assertEqual('https://sg-abc.a.run.app', get.call_args.kwargs['params']['audience'])

    def test_token_is_reused_until_it_nears_expiry(self):
        server_auth.configure({server_auth.MODE_VAR: 'metadata'}, 'https://sg.example.com')
        with unittest.mock.patch.object(requests_retry, 'get',
                                        return_value=_response(200, text=_jwt(10000))) as get, \
             unittest.mock.patch('time.time', return_value=1000):
            server_auth.headers()
            server_auth.headers()
        self.assertEqual(1, get.call_count)

        with unittest.mock.patch.object(requests_retry, 'get',
                                        return_value=_response(200, text=_jwt(20000))) as get, \
             unittest.mock.patch('time.time', return_value=10000 - server_auth.REFRESH_MARGIN):
            server_auth.headers()
        self.assertEqual(1, get.call_count)

    def test_metadata_failure_raises(self):
        server_auth.configure({server_auth.MODE_VAR: 'metadata'}, 'https://sg.example.com')
        with unittest.mock.patch.object(requests_retry, 'get',
                                        return_value=_response(404, text='not found')):
            with self.assertRaises(server_auth.Error):
                server_auth.headers()

    def test_github_oidc_exchanges_for_an_id_token(self):
        token = _jwt(4102444800)
        server_auth.configure(GITHUB_OIDC_ENV, 'https://sg.example.com')
        with unittest.mock.patch.object(
                requests_retry, 'get',
                return_value=_response(200, body={'value': 'gh-jwt'})) as get, \
             unittest.mock.patch.object(
                 requests_retry, 'post',
                 side_effect=[_response(200, body={'access_token': 'fed-token'}),
                              _response(200, body={'token': token})]) as post:
            self.assertEqual({server_auth.HEADER: 'Bearer ' + token}, server_auth.headers())

        self.assertEqual('https://gh.example.com/oidc', get.call_args.args[0])
        self.assertEqual(
            {'audience': 'https://iam.googleapis.com/' + GITHUB_OIDC_ENV[server_auth.PROVIDER_VAR]},
            get.call_args.kwargs['params'])

        sts = post.call_args_list[0]
        self.assertEqual('https://sts.googleapis.com/v1/token', sts.args[0])
        self.assertEqual('gh-jwt', sts.kwargs['json']['subjectToken'])
        self.assertEqual('//iam.googleapis.com/' + GITHUB_OIDC_ENV[server_auth.PROVIDER_VAR],
                         sts.kwargs['json']['audience'])

        gen = post.call_args_list[1]
        self.assertEqual(
            'https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/'
            'runner%40proj.iam.gserviceaccount.com:generateIdToken',
            gen.args[0])
        self.assertEqual('Bearer fed-token', gen.kwargs['headers']['Authorization'])
        self.assertEqual({'audience': 'https://sg.example.com', 'includeEmail': True},
                         gen.kwargs['json'])

    def test_work_manifest_initiate_sends_the_token(self):
        token = _jwt(4102444800)
        server_auth.configure({server_auth.MODE_VAR: 'metadata'}, 'https://sg.example.com')
        with unittest.mock.patch.object(requests_retry, 'get',
                                        return_value=_response(200, text=token)), \
             unittest.mock.patch.object(requests_retry, 'post',
                                        return_value=_response(200, body={'type': 'done'})) as post:
            work_manifest.get('https://sg.example.com', 'cn-1', 'run-1', 'sha-1')
        self.assertEqual({server_auth.HEADER: 'Bearer ' + token},
                         post.call_args.kwargs['headers'])


if __name__ == '__main__':
    unittest.main()
