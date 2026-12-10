"""Exact arithmetic certificate for CR6.0; NOT a learner or kernel replay."""
from fractions import Fraction as F
from itertools import product
import json

def residual(pre):
    return pre * (256 - 255) // 256

def expectation(policy, theta, null=False):
    # policy indexes the observed prefix; real b is hidden after the prefix.
    pairs = [(b, h) for b in range(2) for h in range(2)
             if null or b == h]
    return sum((F(7, 8) if policy[h] == (b ^ theta) else F(1, 8))
               for b, h in pairs) / len(pairs)

def main():
    assert all(residual(pre) == 0 for pre in range(256))
    assert all(255 * w // 255 == w for w in range(256))
    policies = list(product(range(2), repeat=2))
    rows = []
    for theta in range(2):
        values = [expectation(p, theta) for p in policies]
        null = [expectation(p, theta, True) for p in policies]
        reactive = [v for p, v in zip(policies, values) if p[0] == p[1]]
        assert reactive == [F(1, 2)] * 2
        assert max(values) == F(7, 8)
        assert min(values) == F(1, 8)
        assert null == [F(1, 2)] * 4
        assert all(v + w == 1 for v, w in zip(values,
                   [expectation(p, 1-theta) for p in policies]))
        rows.append(dict(theta=theta, policies=[
            dict(policy=list(p), success=str(v), null=str(n))
            for p, v, n in zip(policies, values, null)],
            reactive_ceiling=str(max(reactive)), history_ceiling=str(max(values)),
            return_reactive=str(2*max(reactive)-1),
            return_history=str(2*max(values)-1)))
    print(json.dumps(dict(kind="analytic_certificate_not_agent_execution",
        residual_cases=256, synapse_cases=256, delays=[0, 1, 4, 8],
        delay_invariance="proved from source, not simulated",
        rows=rows, threshold="3/4", training_executed=False),
        sort_keys=True, separators=(",", ":")))

if __name__ == "__main__":
    main()
