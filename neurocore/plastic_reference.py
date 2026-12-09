"""CR2.1 v1: one-pending-action local plasticity on the unchanged E01 kernel."""
from __future__ import annotations

import json
from dataclasses import replace
from .brain_reference import BrainReference, Brain, NeuronSpec, SynapseSpec


class PlasticReference(BrainReference):
    def __init__(self, neurons, synapses, candidates, plastic_indices, *, mode="ACT"):
        super().__init__(neurons, synapses, candidates, tie_policy="first")
        if mode not in ("ACT", "COACT", "FIX", "PERM"):
            raise ValueError("invalid mode")
        self.mode = mode
        self._base = self._brain.synapses
        self._base_hash = self._brain.configuration_hash
        self._indices = tuple(plastic_indices)
        if (not self._indices or len(set(self._indices)) != len(self._indices)
                or any(type(i) is not int or not 0 <= i < len(self._base) for i in self._indices)
                or any(self._base[i].target not in self._candidates or self._base[i].sign != "exc" for i in self._indices)):
            raise ValueError("invalid plastic indices")
        self.weights = tuple(self._base[i].weight for i in self._indices)
        self.e = (0,) * len(self._indices)
        self.last_pre = self.e
        self.pending = None

    def _rebuild(self, weights):
        synapses = list(self._base)
        for i, w in zip(self._indices, weights):
            synapses[i] = replace(synapses[i], weight=w)
        return Brain(self._brain.neurons, synapses)

    def _coactivity(self):
        return tuple(int(bool(p) and self._state.neurons[self._base[i].target].output > 0)
                     for i, p in zip(self._indices, self.last_pre))

    def tick(self, stimuli=None):
        pre = tuple(int(self._state.neurons[self._base[i].source].output > 0) for i in self._indices)
        nxt = self._brain.step(self._state, stimuli)
        self._state, self.last_pre = nxt, pre
        if self.pending is not None and self.mode == "COACT":
            self.e = tuple(max(a, b) for a, b in zip(self.e, self._coactivity()))
        return self.inspect()

    def greedy(self):
        return self.decide().action or self._candidates[0]

    def emit(self, u=1.0, v=0.0):
        if self.pending is not None:
            raise ValueError("one pending action only")
        if len(self._candidates) != 2 or not 0 <= u <= 1 or not 0 <= v <= 1:
            raise ValueError("invalid exploration")
        action = self._candidates[int(v >= .5)] if u < .25 else self.greedy()
        self.pending = action
        self.e = (self._coactivity() if self.mode == "COACT" else
                  tuple(int(bool(p) and self._base[i].target == action) for i, p in zip(self._indices, self.last_pre)))
        return action

    def feedback(self, reward=None):
        if reward is None:
            return None
        if type(reward) is not int or reward not in (-1, 0, 1) or self.pending is None:
            raise ValueError("invalid feedback or no pending action")
        before, mask = self.weights, self.e
        after = before if self.mode == "FIX" else tuple(max(0, min(255, w + 16 * reward * e)) for w, e in zip(before, mask))
        if after != before:
            self._brain = self._rebuild(after)
        self.weights, self.e, self.pending = after, (0,) * len(mask), None
        return before, after, mask

    def snapshot(self):
        return json.dumps(dict(version="CR2.1-v1", base=self._base_hash, mode=self.mode,
                               candidates=list(self._candidates), indices=list(self._indices),
                               weights=list(self.weights), e=list(self.e), last_pre=list(self.last_pre),
                               pending=self.pending, kernel=json.loads(self._brain.checkpoint(self._state))),
                          sort_keys=True, separators=(",", ":"))

    def restore(self, text):
        d = json.loads(text)
        keys = {"version", "base", "mode", "candidates", "indices", "weights", "e", "last_pre", "pending", "kernel"}
        if not isinstance(d, dict) or set(d) != keys or (d["version"], d["base"], d["mode"], d["candidates"], d["indices"]) != ("CR2.1-v1", self._base_hash, self.mode, list(self._candidates), list(self._indices)):
            raise ValueError("incompatible snapshot")
        for k, cap in (("weights", 255), ("e", 1), ("last_pre", 1)):
            if not isinstance(d[k], list) or len(d[k]) != len(self._indices) or any(type(x) is not int or not 0 <= x <= cap for x in d[k]):
                raise ValueError("invalid snapshot vector")
        if d["pending"] not in (None, *self._candidates) or (d["pending"] is None and any(d["e"])):
            raise ValueError("invalid pending state")
        brain = self._rebuild(d["weights"])
        state = brain.restore(json.dumps(d["kernel"]))
        self._brain, self._state = brain, state
        self.weights, self.e, self.last_pre, self.pending = tuple(d["weights"]), tuple(d["e"]), tuple(d["last_pre"]), d["pending"]
