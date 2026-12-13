"""NC-C5 prospective no-training fixture; run from root with pinned runtime."""
import hashlib, itertools, json, os, platform, sys, tempfile, time
from pathlib import Path
import numpy as np
from neurocore.api_v1 import Config, NeuroCore
from compatibility.ncc2_adapter import Adapter, CONFIG, canonical
from compatibility.ncc5_stimuli import apply_event


def hashstr(s): return hashlib.sha256(s.encode()).hexdigest()
def token(t, f, b): return dict(tick=t, kind='token', family=f, bit=b)
def cue(t, c): return dict(tick=t, kind='cue', cue=c)
def absent(t): return dict(tick=t, kind='absence')
def obs(t, *x): return ('observe', x, t)
def adv(n): return ('advance', n)


class Pair:
    def __init__(self, name, cfg, seed, rows):
        self.name, self.cfg, self.seed, self.rows = name, cfg, seed, rows
        self.m, self.d = NeuroCore(cfg, seed), NeuroCore(cfg, seed)
        self.initial = self.d.parameter_digest()
        self.record = dict(case=name, seed=seed, config=dict(families=cfg.families, cues=cfg.cues, actions=cfg.actions, depth=cfg.depth), checks=[])
        rows.append(self.record)

    def check(self, kind, **details):
        a, b = self.m.snapshot(), self.d.snapshot()
        assert a == b and self.m.tick == self.d.tick and self.m.physical_ticks == self.d.physical_ticks == 2*self.d.tick
        assert self.m.parameter_digest() == self.d.parameter_digest() == self.initial
        assert not self.m.inspect()['consequence_received']
        self.record['checks'].append(dict(kind=kind, tick=self.m.tick, status=self.m.inspect()['status'], snapshot=hashstr(a), **details))

    def event(self, event, expected):
        actual = apply_event(self.m, event)
        assert actual == expected, (actual, expected)
        for op in expected:
            if op[0] == 'advance': self.d.advance(op[1])
            else: self.d.observe(op[1], op[2])
        self.check('event', event=event, tape=actual)
        return actual

    def decide(self):
        action = self.m.decide()
        assert action == self.d.decide()
        self.check('decide', action=action)

    def finish(self):
        self.m.finish_without_feedback(); self.d.finish_without_feedback()
        self.check('finish')

    def reject(self, event):
        before = self.m.snapshot()
        try: apply_event(self.m, event)
        except ValueError: pass
        else: raise AssertionError(('accepted invalid', event))
        assert self.m.snapshot() == before
        self.check('reject', event=event)

    def restore(self):
        a = self.m.snapshot()
        self.m = NeuroCore(self.cfg, 102 if self.seed == 101 else 101)
        self.m.restore(a)
        self.check('restore')


def run(rows):
    lo = Config(('f::A', 'f::B'), ('?',), ('opA', 'opB'), 2)
    hi = Config(('q0', 'q1'), tuple('c'+str(i) for i in range(24)), ('u', 'v'), 8)
    for cfg, seed in ((lo, 101), (hi, 102)):
        f0, f1 = cfg.families; c = cfg.cues[-1]
        tapes = {1: set(), 2: set()}
        for count in (1, 2):
            for bits in itertools.product((0,1), repeat=2*count):
                p = Pair(f'D{cfg.depth}-{bits}', cfg, seed, rows)
                tape = []
                for i,b in enumerate(bits,1):
                    f = (f0,f1)[(i-1)%2]
                    tape.extend(p.event(token(i,f,b), (obs(i,'token',f,b),)))
                t = len(bits)+1
                tape.extend(p.event(cue(t,c), (obs(t,'cue',c),)))
                p.decide(); p.finish()
                tapes[count].add(tuple(tape))
        assert [len(tapes[n]) for n in (1,2)] == [4,16]
    p = Pair('clock-guards-restore', hi, 101, rows)
    p.restore()
    assert p.event(token(1,'q0',0),(obs(1,'token','q0',0),)) != (adv(1),)
    p.event(absent(2),(adv(1),))
    p.event(token(4,'q1',1),(adv(1),obs(4,'token','q1',1)))
    p.event(token(10005,'q0',1),(adv(10000),obs(10005,'token','q0',1)))
    p.event(cue(20007,'c23'),(adv(10000),adv(1),obs(20007,'cue','c23')))
    p.restore()
    for e in (token(20008,'q0',0), absent(20008), cue(20008,'c0')): p.reject(e)
    p.decide(); p.restore()
    p.event(token(20008,'q1',0),(obs(20008,'token','q1',0),))
    p.event(absent(20010),(adv(2),))
    p.reject(cue(20011,'c0')); p.finish()
    t=20011
    for e in (None, [], {}, dict(tick=t,kind=[]), dict(tick=t,kind='unknown'), dict(tick=t,kind='simultaneous',events=[]),
              dict(tick=t,kind='token',family='q0',bit=0,extra=1), token(t,'q0',True), token(t,'q0',0.0), token(t,'q0',2), token(t,'q0',None),
              token(t,'unknown',0), token(t,[],0), cue(t,'c24'), cue(t,[]), absent(20010), absent(20009), absent(True), absent(float(t)),
              dict(tick=t,kind='absence',reason='unknown'), dict(tick=t,kind='token',family='q0'), dict(kind='absence')): p.reject(e)
    p.event(cue(t,'c0'),(obs(t,'cue','c0'),)); p.decide(); p.finish()
    z = Pair('zero-vs-absence-zero',lo,101,rows); a = Pair('zero-vs-absence-absent',lo,101,rows)
    assert z.event(token(1,'f::A',0),(obs(1,'token','f::A',0),)) != a.event(absent(1),(adv(1),))
    # Isolated direct controls completed first, then two mediated instances interleaved.
    seqs=[[(token(1,'q0',0),obs(1,'token','q0',0)),(token(2,'q1',1),obs(2,'token','q1',1)),(cue(3,'c0'),obs(3,'cue','c0'))],
          [(token(1,'q0',1),obs(1,'token','q0',1)),(token(2,'q1',0),obs(2,'token','q1',0)),(cue(3,'c23'),obs(3,'cue','c23'))]]
    direct=[NeuroCore(hi,s) for s in (101,102)]; mediated=[NeuroCore(hi,s) for s in (101,102)]
    controls=[]; records=[]
    for d,seq in zip(direct,seqs):
        initial=d.parameter_digest(); checks=[]
        for e,op in seq: d.observe(op[1],op[2]); checks.append(d.snapshot())
        action=d.decide(); checks.append(d.snapshot()); d.finish_without_feedback(); checks.append(d.snapshot())
        assert d.parameter_digest()==initial; controls.append((checks,action,initial))
    for i,(m,seq,(checks,action,initial)) in enumerate(zip(mediated,seqs,controls)):
        r=dict(case='isolation-'+str(i),seed=(101,102)[i],checks=[]);rows.append(r);records.append(r)
    for j in range(3):
        for i,m in enumerate(mediated):
            e,op=seqs[i][j]; assert apply_event(m,e)==(op,) and m.snapshot()==controls[i][0][j]
            records[i]['checks'].append(dict(kind='event',event=e,tape=(op,),snapshot=hashstr(m.snapshot())))
    for i,m in enumerate(mediated):
        assert m.decide()==controls[i][1] and m.snapshot()==controls[i][0][3]
        records[i]['checks'].append(dict(kind='decide',action=controls[i][1],snapshot=hashstr(m.snapshot())))
    for i,m in enumerate(mediated):
        m.finish_without_feedback(); assert m.snapshot()==controls[i][0][4] and m.parameter_digest()==controls[i][2]
        records[i]['checks'].append(dict(kind='finish',snapshot=hashstr(m.snapshot())))
    with tempfile.TemporaryDirectory() as tmp:
        path=str(Path(tmp)/'c2.db'); a=Adapter(path,'fixture',101); d=NeuroCore(CONFIG,101); initial=d.parameter_digest()
        r=dict(case='C2-subset',seed=101,checks=[]);rows.append(r)
        def eq(kind,**kw):
            assert a.core.snapshot()==d.snapshot() and d.parameter_digest()==initial and a.core.parameter_digest()==initial
            r['checks'].append(dict(kind=kind,tick=d.tick,snapshot=hashstr(d.snapshot()),**kw))
        for i,e in enumerate((token(1,'external',0),token(2,'internal',1),cue(3,'choice')),1):
            # Use the existing C2 administrative path for a C5-compiled observation.
            from compatibility.ncc5_stimuli import compile_event
            (op,)=compile_event(CONFIG,a.core.tick,a.core.inspect()['status'],e)
            assert op[0]=='observe'
            event=dict(eid=str(i),kind='observe',minute=op[2],token=op[1]); a.apply(event); d.observe(op[1],op[2]);eq('event',event=event)
        answer=a.apply(dict(eid='4',kind='decide'));assert answer['op']==d.decide();eq('decide',action=answer['op'])
        e=token(5,'internal',0); tape=compile_event(CONFIG,a.core.tick,a.core.inspect()['status'],e)
        assert tape==(adv(1),obs(5,'token','internal',0))
        event=dict(eid='5',kind='observe',minute=5,token=tape[-1][1]);a.apply(event);d.advance(1);d.observe(('token','internal',0),5);eq('event',event=event)
        before=a.snapshot();journal=a.journal();a.apply(event);assert a.snapshot()==before and a.journal()==journal;eq('retry',event=event)
        a.close();a=Adapter(path,'fixture',102);assert a.snapshot()==before and a.journal()==journal;eq('reopen')
        result=dict(eid='6',kind='result',origin='core',action_id=answer['action_id'],op=answer['op'],status='no_evaluable',minute=33,consequence=False,feedback=False,measurement_id='',delta=None)
        assert a.apply(result)==dict(measured=False,consequence=False,reward=None);d.advance(28);eq('result',event=result)
        a.apply(dict(eid='7',kind='finish',action_id=answer['action_id']));d.finish_without_feedback();eq('finish')
        assert a.admin['effects']==0 and len(a.journal())==7;a.close()


if __name__=='__main__':
    assert sys.version_info[:3]==(3,13,5) and np.__version__=='2.3.5'
    rows=[]; start=time.perf_counter(); status='PASS'; error=None
    try: run(rows)
    except BaseException as exc:
        status='FAIL';error=repr(exc)
    result=dict(status=status,error=error,python=platform.python_version(),numpy=np.__version__,threads={k:os.environ.get(k) for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS')},wall_seconds=time.perf_counter()-start,rows=rows)
    Path(sys.argv[1]).write_text(canonical(result)+'\n',encoding='utf-8')
    print(status,error,'cases',len(rows),'checks',sum(len(r['checks']) for r in rows),'wall',result['wall_seconds'])
    sys.exit(status!='PASS')
