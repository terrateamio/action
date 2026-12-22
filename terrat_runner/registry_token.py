import logging


def set_env(env, wm):
    """Set TF_TOKEN_<host> from the registry token of a work manifest with the
    registry capability, and return the token, which the caller registers as a
    secret.  A TF_TOKEN_<host> that env holds already wins, and so does one
    that SECRETS_CONTEXT, VARIABLES_CONTEXT or ENVIRONMENT_CONTEXT sets after
    this call."""
    registry_token = wm.get('registry_token')
    if 'registry' not in wm.get('capabilities', []) or not registry_token:
        return None
    env_name = registry_token['env_name']
    if env_name in env:
        logging.info('REGISTRY_TOKEN : %s : SET BY THE ENVIRONMENT', env_name)
        return None
    logging.info('REGISTRY_TOKEN : %s', env_name)
    env[env_name] = registry_token['token']
    return registry_token['token']
