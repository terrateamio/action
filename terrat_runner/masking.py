def extract(runtime, value):
    """The secrets that the strings in [value] declare to the runtime."""
    if isinstance(value, str):
        return runtime.extract_secrets(value)
    elif isinstance(value, dict):
        ret = []
        for v in value.values():
            ret.extend(extract(runtime, v))
        return ret
    elif isinstance(value, list):
        ret = []
        for v in value:
            ret.extend(extract(runtime, v))
        return ret
    else:
        return []


def _replace(secrets, unmasked, value):
    if isinstance(value, str):
        # If the string exactly matches anything in unmasked then return it
        # unchanged.
        if value in unmasked:
            return value
        for secret in secrets:
            value = value.replace(secret, '***')
        return value
    elif isinstance(value, dict):
        return {k: _replace(secrets, unmasked, v) for k, v in value.items()}
    elif isinstance(value, list):
        return [_replace(secrets, unmasked, v) for v in value]
    else:
        return value


def mask(state, value, unmasked=frozenset()):
    """Replace the secrets of the run, and those that [value] declares, in each
    string of [value].  A string that is in [unmasked] stays as it is."""
    # Sort the secrets by longest-first.  This ensures that the longest secret
    # is always matched first when masking.
    secrets = state.secrets | set(s for s in extract(state.runtime, value) if s)
    return _replace(sorted(secrets, key=len, reverse=True), unmasked, value)
