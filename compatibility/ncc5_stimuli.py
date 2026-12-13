"""NC-C5 neutral stimulus translation; not a policy or durable consumer."""
from compatibility.ncc2_adapter import require


def compile_event(config, tick, status, event):
    require(type(event) is dict and type(event.get('kind')) is str, 'event')
    kind = event['kind']
    keys = {'token': {'tick', 'kind', 'family', 'bit'},
            'cue': {'tick', 'kind', 'cue'}, 'absence': {'tick', 'kind'}}
    require(kind in keys and set(event) == keys[kind], 'schema')
    t = event['tick']
    require(type(t) is int and t > tick, 'clock')
    require(status in ('idle', 'pending'), 'ready')
    token = None
    if kind == 'token':
        require(type(event['family']) is str and event['family'] in config.families, 'family')
        require(type(event['bit']) is int and event['bit'] in (0, 1), 'bit')
        token = ('token', event['family'], event['bit'])
    elif kind == 'cue':
        require(status == 'idle' and type(event['cue']) is str and event['cue'] in config.cues, 'cue')
        token = ('cue', event['cue'])
    gap = t - tick - (token is not None)
    chunks, tail = divmod(gap, 10000)
    return (('advance', 10000),) * chunks + ((('advance', tail),) if tail else ()) + ((('observe', token, t),) if token is not None else ())


def apply_event(core, event):
    tape = compile_event(core.config, core.tick, core.inspect()['status'], event)
    for op in tape:
        if op[0] == 'advance':
            core.advance(op[1])
        else:
            core.observe(op[1], op[2])
    return tape
