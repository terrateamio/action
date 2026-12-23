import collections

Engine = collections.namedtuple(
    'Engine',
    [
        'apply',
        'diff',
        'diff_json',
        'init',
        'name',
        'outputs',
        'plan',
        'unsafe_apply',
        # Per-resource plan change counts as a dict with keys
        # 'created', 'updated', 'deleted', 'replaced', or None when the
        # engine cannot produce them.
        'resource_summary',
        # A function of the state that returns the keys to add to the payload
        # of a failed plan or apply step, or None.
        'failure_payload',
    ],
    defaults=[None],
)


def failure_payload(state):
    f = getattr(state.engine, 'failure_payload', None)
    return (f(state) or {}) if f else {}
