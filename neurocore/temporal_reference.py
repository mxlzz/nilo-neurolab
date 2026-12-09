"""CR3.1 v2: designed recurrent latch, learned plastic action readout."""
from .brain_reference import NeuronSpec, SynapseSpec
from .plastic_reference import PlasticReference


def make_temporal_reference(mode="ACT"):
    neurons=[NeuronSpec(x,kind="input" if x in ("X0","X1","Q") else "compute",decay=255) for x in ("X0","X1","Q","H0","H1","D0","D1")]
    synapses=[SynapseSpec(f"H{i}",f"D{j}",128) for i in range(2) for j in range(2)]
    for i in range(2):
        synapses.extend((SynapseSpec(f"H{i}",f"H{i}",255),SynapseSpec(f"X{i}",f"H{i}",255),SynapseSpec(f"X{i}",f"H{1-i}",255,"inh")))
    return PlasticReference(neurons,synapses,("D0","D1"),range(4),mode=mode)
