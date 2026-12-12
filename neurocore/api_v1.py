"""Internal NeuroCore 1.0 candidate API, only the frozen NC3.1 FULL core.
This interface is not a public release or a security sandbox. Trusted snapshots only.
"""
from .relative_core import RelativeCore, Config

API_VERSION = '1.0'
SNAPSHOT_VERSION = 'NC3.1-exp'
__all__ = ['API_VERSION', 'SNAPSHOT_VERSION', 'Config', 'NeuroCore']

class NeuroCore:
    """One independent mutable brain. Config is immutable; observations are values."""
    __slots__ = ('_core',)

    def __init__(self, config: Config, seed: int):
        self._core = RelativeCore(config, seed, 'FULL')

    @property
    def config(self):
        return self._core.config

    @property
    def tick(self):
        return self._core.tick

    @property
    def physical_ticks(self):
        return self._core.physical_ticks

    def observe(self, event: tuple, tick: int):
        if type(event) is not tuple or len(event) not in (2, 3) or type(event[0]) is not str or type(event[1]) is not str:
            raise ValueError('event must be a token or cue tuple with string names')
        self._core.observe(event, tick)

    def advance(self, n: int = 1):
        self._core.advance(n)

    def decide(self) -> str:
        return self._core.decide()

    def consequence(self, value: int):
        self._core.consequence(value)

    def feedback(self, reward: int | None = None):
        self._core.feedback(reward)

    def finish_without_feedback(self):
        self._core.finish_without_feedback()

    def set_learning(self, enabled: bool):
        self._core.set_learning(enabled)

    def predict(self, cue: str, action: str) -> tuple:
        if type(cue) is not str or type(action) is not str:
            raise ValueError('cue/action must be strings')
        return self._core.predict(cue, action)

    def representation(self) -> tuple:
        return tuple(map(float, self._core.representation()))

    def memory_values(self) -> tuple:
        return self._core.memory_values()

    def inspect(self) -> dict:
        c = self._core
        r = c.inspect()
        return dict(api_version=API_VERSION, snapshot_version=SNAPSHOT_VERSION,
                    tick=r['tick'], physical_ticks=r['physical_ticks'],
                    gate=r['gate'], lag=tuple(r['lag']), h=r['h'], learning=r['learning'],
                    status='ready' if c.ready is not None else 'pending' if c.pending is not None else 'idle',
                    consequence_received=c.pending is not None and c.pending[5] is not None,
                    selector_evidence=c.losses[0]-c.losses[1],
                    reader_bytes=r['reader_bytes'], encoder_bytes=r['encoder_bytes'],
                    additional_reader_bytes=r['additional_reader_bytes'],
                    neurons=r['neurons'], synapses=r['synapses'],
                    model_rows=len(c.models), predictor_rows=len(c.predictor))

    def parameter_digest(self) -> str:
        return self._core.parameters()

    def snapshot(self) -> str:
        return self._core.snapshot()

    def restore(self, snapshot: str):
        # Core restore builds a separate state and commits only after validation.
        try:
            self._core.restore(snapshot)
        except (ValueError, TypeError, KeyError, IndexError, OverflowError, AttributeError, RecursionError) as exc:
            raise ValueError('invalid or incompatible snapshot') from exc
