"""Exact local overlay recipe for the two C-phase finite guards; no product edits."""

from __future__ import annotations

import hashlib

GUARD = b"if(!finite(n)){atomicOr(&pr[4],1u);return;}"
PINS = {
    "c": {
        "old": "34eb882012f0e63cb87190444233469e290d5b8cb0ab24b6ecfbce1d1cfc0d1b",
        "new": "36aac4fc917f2e8c58707240ff1a94580efed508c8749b1116bfce79f9c7ea2f",
        "anchor": b"let n=inputs_buf[0];let base=c_ctl[65]*64u;",
    },
    "shared": {
        "old": "9e14a8e2cada3145df571ed74b39aabebe862294d893380cade6368d4ad16b7a",
        "new": "97144099896e373a304374249ce4453cbd063bf29b8bbffd373d5d08d76595cb",
        "anchor": b"if(phase==1u){if(atomicLoad(&pr[4])!=0u){return;}let base=c_ctl[65]*64u;",
    },
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build(role, raw):
    """Fail closed unless old and new source bytes match fixed candidate pins."""
    if role not in PINS or type(raw) is not bytes:
        raise ValueError("overlay_role")
    pin = PINS[role]
    if sha(raw) != pin["old"] or raw.count(pin["anchor"]) != 1:
        raise ValueError("overlay_old_pin")
    anchor = pin["anchor"]
    patched = anchor.replace(b"let base=", GUARD + b"let base=")
    updated = raw.replace(anchor, patched, 1)
    if (
        sha(updated) != pin["new"]
        or len(updated) - len(raw) != len(GUARD)
        or updated.count(patched) != 1
        or updated.replace(patched, anchor, 1) != raw
    ):
        raise ValueError("overlay_new_pin")
    return updated


def evidence(role):
    pin = PINS[role]
    return {
        "original_sha256": pin["old"],
        "candidate_sha256": pin["new"],
        "inserted_bytes": len(GUARD),
    }
