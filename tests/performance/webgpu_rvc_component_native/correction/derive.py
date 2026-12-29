"""Permit exactly one native invocation of cell 9; no other A1 observer edits."""

import hashlib


def sha(b):
    return hashlib.sha256(b).hexdigest()


A1_WORKER = "7a2fcfe82058ca5a320ed66cfddb4ce013c93038678859e956b775c6e2d5807d"
OLD = b"self.onmessage=e=>{run(e.data).then("
NEW = (
    b"let started=false;\nself.onmessage=e=>{"
    b"if(started||e.data!==9){postMessage({ok:false,label:'diagnostic_roster'});return;}"
    b"started=true;run(9).then("
)


def derive(raw):
    if sha(raw) != A1_WORKER or raw.count(OLD) != 1:
        raise ValueError("parent_worker_pin")
    new = raw.replace(OLD, NEW)
    if new.count(NEW) != 1 or new.replace(NEW, OLD) != raw:
        raise ValueError("reverse_exact")
    return new
