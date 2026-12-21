"""Scheduling only: batch independent RK4 requests without changing any GN rule."""

import numpy as np


def drive_gn_requests(origins, sessions, transitions, check, *, record=None):
    """Run one original scalar continuation per row, advancing only live rows."""
    results = [None] * len(sessions)
    live = {}

    def resume(i, response, first=False):
        check()
        try:
            live[i] = next(sessions[i]) if first else sessions[i].send(response)
        except StopIteration as done:
            results[i] = done.value
            live.pop(i, None)

    try:
        for i in range(len(sessions)):
            resume(i, None, first=True)
        while live:
            check()
            ids = list(live)
            if record is not None:
                stencil = sum(live[i][0] == "stencil" for i in ids)
                if stencil:
                    record("gn_stencil_requests", stencil)
                if stencil < len(ids):
                    record("gn_trial_requests", len(ids) - stencil)
            commands = np.asarray([live[i][1] for i in ids])
            returned = transitions(origins[ids], commands)
            check()
            for i, response in zip(ids, returned, strict=True):
                resume(i, response)
    finally:
        for session in sessions:
            session.close()
    return results
