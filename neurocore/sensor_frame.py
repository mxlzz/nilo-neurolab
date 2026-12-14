"""Bounded lossless frame codec for existing binary sensory interface (NC-U3)."""
from dataclasses import dataclass
from .dynamic_actions import need

@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    values: tuple
    optional: bool=False
    def __post_init__(self):
        need(type(self.name) is str and 0<len(self.name)<=64,'name')
        need(self.kind in ('bool','int') and type(self.optional) is bool,'field type')
        need(type(self.values) is tuple and 2<=len(self.values)<=8,'values')
        t=bool if self.kind=='bool' else int
        need(all(type(x) is t for x in self.values) and len(set(self.values))==len(self.values),'value types')
        if self.kind=='bool':need(self.values==(False,True),'boolean alphabet')
    @property
    def width(self):return (len(self.values)-1).bit_length()+int(self.optional)

@dataclass(frozen=True)
class Frame:
    fields: tuple
    depth: int
    def __post_init__(self):
        need(type(self.fields) is tuple and self.fields and all(type(f) is Field for f in self.fields),'fields')
        need(len({f.name for f in self.fields})==len(self.fields),'duplicate field')
        need(type(self.depth) is int and 2<=self.depth<=8 and sum(f.width for f in self.fields)<=self.depth,'depth')
    def encode(self,values):
        need(type(values) is dict and set(values)=={f.name for f in self.fields},'keys')
        out=[]
        for f in self.fields:
            v=values[f.name];w=f.width-int(f.optional)
            if f.optional:out.append(int(v is not None))
            if v is None:
                need(f.optional,'required field');idx=0
            else:
                need(type(v) is (bool if f.kind=='bool' else int) and v in f.values,'value');idx=f.values.index(v)
            out.extend((idx>>i)&1 for i in range(w-1,-1,-1))
        return tuple(out+[0]*(self.depth-len(out)))
    def decode(self,bits):
        need(type(bits) is tuple and len(bits)==self.depth and all(type(b) is int and b in (0,1) for b in bits),'bits')
        out={};i=0
        for f in self.fields:
            present=bits[i] if f.optional else 1;i+=int(f.optional);w=f.width-int(f.optional)
            idx=0
            for b in bits[i:i+w]:idx=2*idx+b
            i+=w
            need(idx<len(f.values) and (present or idx==0),'noncanonical field')
            out[f.name]=f.values[idx] if present else None
        need(not any(bits[i:]),'padding');need(self.encode(out)==bits,'canonical');return out
    def apply(self,m,values,cue,family='x'):
        bits=self.encode(values)
        need(m.idle() and self.depth==m.config.depth and cue in m.config.cues and family in m.config.families,'frame host')
        need(len(m.trace)<m.limit,'trace full')
        for b in bits:m.observe(('token',family,b),m.tick+1)
        need(tuple(m.memory_values()[0])==tuple(2*b-1 for b in reversed(bits)),'frame memory')
        m.observe(('cue',cue),m.tick+1)
        return bits
