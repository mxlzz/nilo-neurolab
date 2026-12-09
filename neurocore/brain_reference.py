"""CR2.0 technical adapter: no plasticity or historical-fidelity claim."""
from __future__ import annotations

from dataclasses import asdict
import json
from typing import Mapping, Sequence

from inherited.experiments.neurolab.kernel import Brain, NeuronSpec, SynapseSpec
from inherited.experiments.neurolab.circuit import choose_action, Choice


class BrainReference:
    """Persistent configurable E01 network. All weights are fixed in v0."""

    def __init__(self, neurons: Sequence[NeuronSpec],
                 synapses: Sequence[SynapseSpec], candidates: Sequence[str],
                 *, tie_policy: str = "abstain"):
        self._brain = Brain(neurons, synapses)
        self._candidates = tuple(candidates)
        self._tie_policy = tie_policy
        allowed = {n.id for n in self._brain.neurons if n.kind == "compute"}
        if (not self._candidates or len(set(self._candidates)) != len(self._candidates)
                or not set(self._candidates) <= allowed
                or tie_policy not in ("first", "abstain")):
            raise ValueError("invalid decision configuration")
        self._state = self._brain.initial()

    def tick(self, stimuli: Mapping[str, int] | None = None) -> dict:
        self._state = self._brain.step(self._state, stimuli)
        return self.inspect()

    def decide(self) -> Choice:
        return choose_action(self._state, self._candidates, self._tie_policy)

    def feedback(self, reward: None = None) -> None:
        if reward is not None:
            raise ValueError("CR2.0 has fixed weights; reward is unsupported")

    def inspect(self) -> dict:
        return asdict(self._state)

    def snapshot(self) -> str:
        return json.dumps({
            "version": "CR2.0-v0",
            "candidates": list(self._candidates),
            "tie_policy": self._tie_policy,
            "kernel": json.loads(self._brain.checkpoint(self._state)),
        }, sort_keys=True, separators=(",", ":"))

    def restore(self, text: str) -> None:
        data = json.loads(text)
        if (not isinstance(data, dict)
                or set(data) != {"version", "candidates", "tie_policy", "kernel"}
                or data["version"] != "CR2.0-v0"
                or data["candidates"] != list(self._candidates)
                or data["tie_policy"] != self._tie_policy):
            raise ValueError("incompatible reference snapshot")
        if not isinstance(data["kernel"], dict):
            raise ValueError("invalid kernel snapshot")
        self._state = self._brain.restore(json.dumps(data["kernel"]))
