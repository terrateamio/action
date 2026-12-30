import json
import logging
import sys


# A line of a secret that has more than one line can be as short as a brace.
# Masking such a line would hide unrelated output.
MIN_LINE_LENGTH = 8

# Longest first, so that a secret that contains another one is replaced whole.
# This is module state because a worker process gets a copy of the runtime
# object, but inherits the module and the streams.
_secrets = []


def _forms(secret):
    """The forms in which the log can show [secret]: output is logged one line
    at a time, and a command is logged with its arguments quoted."""
    lines = [line for line in secret.splitlines() if line.strip()]
    if len(lines) > 1:
        lines = [line for line in lines if len(line) >= MIN_LINE_LENGTH]
    return set([secret, repr(secret)[1:-1], json.dumps(secret)[1:-1]] + lines)


def add_secret(secret):
    global _secrets
    if secret.strip():
        _secrets = sorted(set(_secrets) | _forms(secret), key=len, reverse=True)


def mask(s):
    for secret in _secrets:
        s = s.replace(secret, '***')
    return s


class MaskedStream(object):
    def __init__(self, stream):
        self._stream = stream

    def write(self, s):
        self._stream.write(mask(s))
        return len(s)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def __getattr__(self, name):
        return getattr(self._stream, name)


def install():
    """Mask what this process and its workers write to stdout, stderr and the
    log.  A command that inherits the streams writes past the mask."""
    if isinstance(sys.stderr, MaskedStream):
        return

    stderr = sys.stderr
    sys.stdout = MaskedStream(sys.stdout)
    sys.stderr = MaskedStream(stderr)
    for handler in logging.getLogger().handlers:
        if getattr(handler, 'stream', None) is stderr:
            handler.setStream(sys.stderr)
