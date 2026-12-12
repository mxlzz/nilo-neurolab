"""Run from repository root: PYTHONPATH=. python examples/neurocore_v1_example.py"""
from neurocore.api_v1 import Config, NeuroCore, API_VERSION

def main():
    cfg = Config(('left', 'right'), ('ask',), ('a', 'b'), 4)
    brain = NeuroCore(cfg, 17)
    for _ in range(128):
        brain.observe(('token', 'left', 1), brain.tick + 1)
        brain.observe(('token', 'right', 1), brain.tick + 1)
        brain.observe(('cue', 'ask'), brain.tick + 1)
        action = brain.decide()
        brain.advance(8)
        brain.consequence(1 if action == 'b' else 0)
        brain.feedback(1 if action == 'b' else -1)
    peer = NeuroCore(cfg, 0)
    peer.restore(brain.snapshot())
    assert peer.snapshot() == brain.snapshot()
    for item in (brain, peer):
        item.set_learning(False)
        item.advance(64)
        item.observe(('token', 'left', 1), item.tick + 1)
        item.observe(('token', 'right', 1), item.tick + 1)
        item.observe(('cue', 'ask'), item.tick + 1)
        assert item.decide() == 'b'
    assert brain.snapshot() == peer.snapshot()
    print('API', API_VERSION, 'action', 'b', 'tick', brain.tick, 'restored exactly')

if __name__ == '__main__':
    main()
