import requests_retry


class Error(Exception):
    pass


def get_auth_token(provider_id, web_identity_token):
    url = 'https://sts.googleapis.com/v1/token'
    data = {
        'audience': '//iam.googleapis.com/' + provider_id,
        'grantType': 'urn:ietf:params:oauth:grant-type:token-exchange',
        'requestedTokenType': 'urn:ietf:params:oauth:token-type:access_token',
        'scope': 'https://www.googleapis.com/auth/cloud-platform',
        'subjectTokenType': 'urn:ietf:params:oauth:token-type:jwt',
        'subjectToken': web_identity_token,
    }
    headers = {
        'Accept': 'application/json',
        'Content-Type': 'application/json',
    }

    ret = requests_retry.post(url, headers=headers, json=data)
    if ret.status_code == 200:
        return ret.json()['access_token']
    else:
        raise Error(ret.content.decode('utf-8'))
