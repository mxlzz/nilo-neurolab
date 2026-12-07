"""R0.3 candidate: P1.1 FIR/CTX recurrence-free readout, causal streaming API."""
import hashlib
import json
import math
import numbers
import numpy as np

MODELS = ('FIR-SHARED-RECENT', 'CTX-RECENT')
LIMIT = 2**63-1
LAMBDA = .995
DELTA = 1e-10
POLICY = "numerical_tie_plus_v2"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _number(v):
    return isinstance(v, numbers.Real) and not isinstance(v, (bool, np.bool_))


def _json(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def action_for_score(p):
    """Finite clipped score; explicit numerical tie selects +1."""
    return -1 if p < -DELTA else 1


class Reference:
    """One instance, one immediate feedback event per observation; no delayed credit."""
    def __init__(self, model=MODELS[0]):
        _require(model in MODELS, 'model')
        self._model = model
        self._ctx = model == MODELS[1]
        m, d = (2, 2) if self._ctx else (1, 4)
        self._w = np.zeros((m, d), dtype=np.float64)
        self._P = np.tile(np.eye(d)*10., (m, 1, 1))
        self._n = np.zeros(m, dtype=np.int64)
        self._t, self._prev, self._phase = -1, 0, 'EMPTY'
        self._phi, self._c, self._a = None, 0, 0

    @staticmethod
    def _observation(x):
        _require(isinstance(x, (tuple, list, np.ndarray)) and len(x)==4, 'observation shape')
        _require(all(_number(v) for v in x), 'observation type')
        s, u1, u2, bias = map(float, x)
        _require(s in (-1., 1.) and bias==1. and math.isfinite(u1) and math.isfinite(u2), 'observation domain')
        _require(abs(u1*u1+u2*u2-1.)<=1e-10, 'unit vector')
        return int(s), np.array([u1, u2], dtype=np.float64)

    def warmup(self, x):
        _require(self._phase=='EMPTY', 'warmup order')
        s, _ = self._observation(x)
        self._prev, self._t, self._phase = s, 0, 'READY'

    def observe(self, x):
        _require(self._phase=='READY' and self._t<LIMIT, 'observe order/overflow')
        s, u = self._observation(x)
        c = self._prev
        phi = u if self._ctx else np.concatenate((u, c*u))/np.sqrt(2.)
        self._c, self._phi, self._prev = c, phi, s
        self._t += 1
        self._phase = 'OBSERVED'

    @property
    def observed_context(self):
        """Read-only diagnostic; never an input to the learner."""
        _require(self._phase in ('OBSERVED','DECIDED'), 'context unavailable')
        return self._c

    def decide(self):
        _require(self._phase=='OBSERVED', 'decide order')
        j = int(self._c<0) if self._ctx else 0
        raw = float(self._w[j]@self._phi)
        _require(math.isfinite(raw), 'nonfinite prediction')
        p = max(-1., min(1., raw))
        self._a = action_for_score(p)
        self._phase = 'DECIDED'
        return self._t, p, self._a

    def finish(self, tick, reward=None):
        _require(self._phase=='DECIDED' and type(tick) is int and tick==self._t, 'finish order/token')
        if reward is not None:
            _require(_number(reward), 'reward type')
            r = float(reward)
            _require(math.isfinite(r) and -.85<=r<=.85, 'reward domain')
            j = int(self._c<0) if self._ctx else 0
            _require(self._n[j]<LIMIT, 'count overflow')
            w, P, phi = self._w[j], self._P[j], self._phi
            with np.errstate(over='raise', invalid='raise', divide='raise'):
                v = P@phi
                den = LAMBDA+phi@v
                _require(math.isfinite(den) and den>0., 'nonpositive denominator')
                k = v/den
                wn = w+k*(self._a*r-w@phi)
                pn = (P-np.outer(k,v))/LAMBDA
                pn = (pn+pn.T)*.5
                _require(np.isfinite(wn).all() and np.isfinite(pn).all(), 'nonfinite update')
            self._w[j], self._P[j] = wn, pn
            self._n[j] += 1
        self._phase, self._phi, self._c, self._a = 'READY', None, 0, 0

    def _payload(self):
        return dict(schema='neurocore.reference',version=2,model=self._model,dtype='float64/int64',
                    config={'lambda':LAMBDA,'initial_precision':10.,'delta':DELTA,'policy':POLICY},t=self._t,prev_s=self._prev,
                    phase=self._phase,w=self._w.tolist(),P=self._P.tolist(),n=self._n.tolist())

    def snapshot(self):
        _require(self._phase in ('EMPTY','READY'), 'pending observation')
        p = self._payload()
        return _json({'payload':p,'sha256':_sha(_json(p))})

    def restore(self, raw):
        """Replace state atomically after validating canonical snapshot; not authentication."""
        _require(self._phase in ('EMPTY','READY'), 'pending observation')
        _require(type(raw) is bytes and len(raw)<=65536, 'snapshot type/size')
        doc = json.loads(raw)
        _require(type(doc) is dict and set(doc)=={'payload','sha256'}, 'snapshot envelope')
        p = doc['payload']
        _require(type(p) is dict and set(p)==set(self._payload()), 'snapshot schema')
        _require(_json(doc)==raw and _sha(_json(p))==doc['sha256'], 'snapshot canonical/hash')
        for key in ('schema','version','model','dtype','config'):
            _require(_json(p[key])==_json(self._payload()[key]), 'snapshot configuration')
        t, s, phase = p['t'], p['prev_s'], p['phase']
        _require(type(t) is int and type(s) is int and -1<=t<=LIMIT, 'snapshot clock')
        _require((phase=='EMPTY' and t==-1 and s==0) or (phase=='READY' and t>=0 and s in (-1,1)), 'snapshot phase')
        _require(type(p['n']) is list and len(p['n'])==len(self._n) and all(type(n) is int and 0<=n<=LIMIT for n in p['n']), 'snapshot counts')
        _require(sum(p['n'])<=max(t,0), 'snapshot count exceeds clock')
        def numeric_list(v):
            return all(numeric_list(a) for a in v) if type(v) is list else type(v) in (float,int)
        _require(numeric_list(p['w']) and numeric_list(p['P']), 'snapshot numeric types')
        w, P, n = np.array(p['w'],dtype=np.float64), np.array(p['P'],dtype=np.float64), np.array(p['n'],dtype=np.int64)
        _require(w.shape==self._w.shape and P.shape==self._P.shape and n.shape==self._n.shape, 'snapshot shapes')
        _require(np.isfinite(w).all() and np.isfinite(P).all() and np.max(np.abs(P-P.transpose(0,2,1)))<1e-10, 'snapshot covariance')
        _require(np.min(np.linalg.eigvalsh(P))>0., 'snapshot SPD')
        if phase=='EMPTY':
            initial=Reference(self._model)
            _require(w.tobytes()==initial._w.tobytes() and P.tobytes()==initial._P.tobytes() and n.tobytes()==initial._n.tobytes(), 'empty state')
        self._w,self._P,self._n,self._t,self._prev,self._phase = w,P,n,t,s,phase
        self._phi,self._c,self._a = None,0,0

    def logical_bytes(self):
        """Explicit numeric arrays + logical scalar layout, not Python RAM."""
        return self._w.nbytes+self._P.nbytes+self._n.nbytes+27+(self._phi.nbytes+2 if self._phi is not None else 0)
