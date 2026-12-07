"""R2.1: finite two-decision transition reference. No evaluator dependencies."""
import hashlib
import json
import math
import numpy as np

VARIANTS = ('Q90', 'Q00', 'MC90', 'MODEL90')
ALPHA, EPSILON, TIE = .25, .25, 1e-10
LIMIT = 2**63 - 1


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def envelope(p):
    return canonical({'payload': p, 'sha256': hashlib.sha256(canonical(p)).hexdigest()})


class TransitionReference:
    """Six public observations, binary actions, maximum two transitions per episode."""
    def __init__(self, variant, seed):
        require(variant in VARIANTS and type(seed) is int and seed >= 0, 'configuration')
        self.variant = variant
        self.gamma = 0. if variant == 'Q00' else .9
        self.rng = np.random.Generator(np.random.PCG64(seed))
        self.values = np.zeros((6, 2), dtype=np.float64)
        self.edges = np.full((6, 2), -2, dtype=np.int8) if variant == 'MODEL90' else None
        self.visits = np.zeros((6, 2), dtype=np.int64)
        self.tick = 0
        self.step = 0
        self.phase = 'READY'
        self.expected = None
        self.s = self.a = self.mode = None
        self.buffer = None

    def scores(self, s, depth):
        require(type(s) is int and 0 <= s < 6 and depth in (1,2), 'score input')
        if self.edges is None:
            return self.values[s].copy()
        v = self.values[s].copy()
        if depth == 2:
            for a in (0,1):
                ns = int(self.edges[s,a])
                if ns >= 0:
                    v[a] += self.gamma * float(np.max(self.values[ns]))
        return v

    def observe(self, s):
        require(self.phase == 'READY' and self.tick < LIMIT, 'observe order/overflow')
        require(type(s) is int and 0 <= s < 6 and (self.expected is None or s == self.expected), 'observation')
        self.s = s
        self.phase = 'OBSERVED'

    def decide(self, explore):
        require(self.phase == 'OBSERVED' and type(explore) is bool, 'decide order/type')
        require(self.mode is None or self.mode == explore, 'mixed episode mode')
        v = self.scores(self.s, 2-self.step)
        require(np.isfinite(v).all(), 'nonfinite score')
        a = 0 if float(v[0]-v[1]) > TIE else 1
        if explore:
            e, u = self.rng.random(2)
            if e < EPSILON:
                a = int(u >= .5)
        self.a, self.mode = a, explore
        self.tick += 1
        self.phase = 'DECIDED'
        return self.tick, v, (-1,1)[a]

    def finish(self, token, reward, next_s, terminal):
        require(self.phase == 'DECIDED' and type(token) is int and token == self.tick, 'finish token/order')
        require(type(terminal) is bool and terminal == (self.step == 1), 'terminal/horizon')
        require((terminal and next_s is None) or (not terminal and type(next_s) is int and 0<=next_s<6), 'successor')
        require((reward is not None) == self.mode, 'mixed reward/exploration mode')
        if reward is not None:
            require(type(reward) in (float,int) and math.isfinite(reward) and reward in (0.,.8), 'reward domain')
            require(self.step == 1 or reward == 0., 'nonterminal reward')
            require(self.visits[self.s,self.a] < LIMIT, 'visit overflow')
            s,a,r = self.s,self.a,float(reward)
            if self.variant == 'MC90':
                if terminal:
                    s0,a0 = self.buffer
                    self.values[s0,a0] += ALPHA*(self.gamma*r-self.values[s0,a0])
                    self.values[s,a] += ALPHA*(r-self.values[s,a])
                else:
                    self.buffer = (s,a)
            elif self.variant == 'MODEL90':
                edge = -1 if terminal else next_s
                require(self.edges[s,a] in (-2,edge), 'inconsistent deterministic edge')
                self.edges[s,a] = edge
                self.values[s,a] += ALPHA*(r-self.values[s,a])
            else:
                target = r if terminal else r+self.gamma*float(np.max(self.values[next_s]))
                self.values[s,a] += ALPHA*(target-self.values[s,a])
            self.visits[s,a] += 1
        self.s = self.a = None
        self.phase = 'READY'
        if terminal:
            self.step,self.expected,self.mode,self.buffer = 0,None,None,None
        else:
            self.step,self.expected = 1,next_s

    def _payload(self):
        return dict(schema='neurocore.transition_reference',version=1,variant=self.variant,
                    alpha=ALPHA,gamma=self.gamma,epsilon=EPSILON,tie=TIE,tick=self.tick,
                    values=self.values.tolist(),visits=self.visits.tolist(),
                    edges=None if self.edges is None else self.edges.tolist(),rng=self.rng.bit_generator.state)

    def snapshot(self):
        require(self.phase=='READY' and self.step==0, 'snapshot boundary')
        return envelope(self._payload())

    def restore(self, raw):
        require(self.phase=='READY' and self.step==0 and type(raw) is bytes and len(raw)<=65536, 'restore boundary/size')
        doc = json.loads(raw)
        require(type(doc) is dict and set(doc)=={'payload','sha256'}, 'snapshot envelope')
        p=doc['payload']; require(type(p) is dict and set(p)==set(self._payload()) and envelope(p)==raw, 'snapshot schema/checksum')
        for k in ('schema','version','variant','alpha','gamma','epsilon','tie'):
            require(canonical(p[k])==canonical(self._payload()[k]), 'snapshot config')
        t=p['tick']; require(type(t) is int and 0<=t<=LIMIT and t%2==0, 'snapshot tick')
        def matrix(v, types, pred):
            return type(v) is list and len(v)==6 and all(type(row) is list and len(row)==2 and all(type(x) in types and pred(x) for x in row) for row in v)
        require(matrix(p['values'],(int,float),lambda x:math.isfinite(x) and 0<=x<=.8), 'snapshot values')
        require(matrix(p['visits'],(int,),lambda x:0<=x<=LIMIT) and sum(map(sum,p['visits']))<=t, 'snapshot visits')
        if self.edges is None:
            require(p['edges'] is None, 'snapshot edges')
        else:
            require(matrix(p['edges'],(int,),lambda x:-2<=x<=5), 'snapshot edges')
        rng=np.random.Generator(np.random.PCG64(0)); rng.bit_generator.state=p['rng']
        self.values=np.array(p['values'],dtype=np.float64); self.visits=np.array(p['visits'],dtype=np.int64)
        self.edges=None if p['edges'] is None else np.array(p['edges'],dtype=np.int8)
        self.tick,self.rng=t,rng

    def learned_bytes(self):
        return self.values.nbytes + (0 if self.edges is None else self.edges.nbytes)

    def numeric_array_bytes(self):
        return self.learned_bytes()+self.visits.nbytes
