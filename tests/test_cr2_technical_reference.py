"""One deterministic technical fixture; not a scientific trial."""
import unittest
from neurocore.brain_reference import BrainReference, NeuronSpec, SynapseSpec


def make(tie_policy="abstain", equal=False):
    neurons = [NeuronSpec("I", kind="input", decay=255)] + [
        NeuronSpec(n, decay=255) for n in ("A", "B", "R")]
    synapses = [
        SynapseSpec("I", "A", 255),
        SynapseSpec("I", "B", 255 if equal else 127),
        SynapseSpec("A", "R", 255),
        SynapseSpec("R", "A", 255),
    ]
    return BrainReference(neurons, synapses, ("A", "B"), tie_policy=tie_policy)


class TechnicalReferenceTest(unittest.TestCase):
    def test_persistence_and_causal_order(self):
        a, b = make(), make()
        self.assertEqual(a.decide().status, "inactive")
        self.assertEqual(a.tick({"I": 200})["tick"], 1)
        self.assertEqual(a.decide().status, "inactive")
        a.tick()
        self.assertEqual(a.decide().action, "A")
        self.assertEqual(dict(a.decide().scores), {"A": 200, "B": 99})
        saved = a.snapshot()
        b.restore(saved)
        self.assertEqual(b.snapshot(), saved)
        for _ in range(2):
            self.assertEqual(a.tick(), b.tick())
            self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.decide().action, "A")
        self.assertEqual(dict(a.decide().scores)["A"], 200)
        b.tick({"I": 77})
        self.assertNotEqual(a.snapshot(), b.snapshot())
        before = a.snapshot()
        a.inspect()["neurons"]["A"]["output"] = 0
        a.decide()
        a.feedback(None)
        self.assertEqual(a.snapshot(), before)

    def test_errors_and_tie(self):
        a = make()
        before = a.snapshot()
        for bad in ({"A": 1}, {"I": 256}):
            with self.assertRaises(ValueError):
                a.tick(bad)
            self.assertEqual(a.snapshot(), before)
        for reward in (0, 1):
            with self.assertRaises(ValueError):
                a.feedback(reward)
            self.assertEqual(a.snapshot(), before)
        for other in (make(equal=True), make(tie_policy="first")):
            with self.assertRaises(ValueError):
                a.restore(other.snapshot())
            self.assertEqual(a.snapshot(), before)
        for policy, action in (("abstain", None), ("first", "A")):
            t = make(tie_policy=policy, equal=True)
            t.tick({"I": 200})
            t.tick()
            self.assertEqual(t.decide().status, "tie")
            self.assertEqual(t.decide().action, action)


if __name__ == "__main__":
    unittest.main(verbosity=2)
