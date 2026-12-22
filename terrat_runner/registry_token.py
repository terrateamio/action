import logging

PREFIX = 'TF_TOKEN_'


def host_of(name):
    """The host that a TF_TOKEN_<host> variable names, read as Terraform reads
    it: '__' is a dash, '_' is a dot, and the case of the host does not count.
    The prefix is in upper case only."""
    if not name.startswith(PREFIX):
        return None
    return name[len(PREFIX):].replace('__', '-').replace('_', '.').lower()


def set_env(env, wm):
    """Set TF_TOKEN_<host> from the registry token of a work manifest with the
    registry capability, and return the token, which the caller registers as a
    secret.  A TF_TOKEN_<host> of the same host that env holds already wins, so
    call this after SECRETS_CONTEXT, VARIABLES_CONTEXT and ENVIRONMENT_CONTEXT
    are in env."""
    registry_token = wm.get('registry_token')
    if 'registry' not in wm.get('capabilities', []) or not registry_token:
        return None
    env_name = registry_token['env_name']
    host = host_of(env_name)
    for name in env:
        if host_of(name) == host:
            logging.info('REGISTRY_TOKEN : %s : SET BY THE ENVIRONMENT', name)
            return None
    logging.info('REGISTRY_TOKEN : %s', env_name)
    env[env_name] = registry_token['token']
    return registry_token['token']
