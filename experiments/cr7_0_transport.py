"""Decode lossless transport of observed CR7.0 actions; not a new experiment."""
import base64, json, sys, zlib
from pathlib import Path
from experiments.cr7_0 import canon, sha, tape_for, pack, unpack

def decode(encoded):
    d=json.loads(zlib.decompress(base64.b64decode(encoded,validate=True)))
    assert d["format"]=="CR7.0-greedy-action-record-v1"
    records=[]
    for rec in d["records"]:
        i=rec[0]
        tape=tape_for(2026121007000+i)
        assert sha(canon(tape))==rec[2]
        uv=[(u,v) for blocks in tape[1] for events,_ in blocks for c,b,delay,u,v,uy in events]
        restored=[]
        for packed in rec[3:]:
            bits=iter(unpack(packed))
            xs=[int(v>=.5) if u<.5 else next(bits) for u,v in uv]
            assert next(bits,None) is None
            restored.append(pack(xs))
        records.append(rec[:3]+restored)
    raw=canon(dict(format="CR7.0-action-replay-v1",records=records,summary_sha256=d["summary_sha256"]))
    assert sha(raw)==d["original_sha256"]
    return raw

if __name__=="__main__":
    Path(sys.argv[2]).write_bytes(decode(Path(sys.argv[1]).read_bytes()))
