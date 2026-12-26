"""Independent FP32 order/guard witnesses; no WGSL execution is implied."""

import numpy as np
from cpu_oracle_fp32 import evaluate

F = np.float32


def pick(scores, valid, incumbent=None):
    """Strict first minimum, optionally seeded with the initial winner."""
    answer = incumbent
    for idx, (score, allowed) in enumerate(zip(scores, valid, strict=True)):
        if allowed and (answer is None or score < answer[1]):
            answer = (idx, score)
    return answer


# Distinct adjacent representable values must not become a tolerance tie.
scores = np.array([0.5] * 4, dtype=F)
scores[1:3] = np.nextafter(F(0.5), F(0.0))
assert scores.view(np.uint32).tolist() == [
    1056964608,
    1056964607,
    1056964607,
    1056964608,
]
assert pick(scores, [True] * 4) == (1, scores[1])
assert pick(scores[:3], [False, True, True]) == (1, scores[1])
assert pick(scores[:3], [False] * 3) is None
assert pick(scores[1:3], [True, True], (-1, scores[1])) == (-1, scores[1])

# Flat dynamics f(x,u)=0; all action candidates have the same score.
# One active neuron per layer yields forward logit 1 at x=center. Its
# endpoint differential exceeds f32_max because scale[0]=1e-10.
x0 = np.array([0.5, 0, 0, 0, 0, 0], dtype=F)
lo, hi = -np.ones(6, F), np.ones(6, F)
ulo, uhi = -np.ones(2, F), np.ones(2, F)
scale = np.array([1e-10, 1, 1, 1, 1, 1], dtype=F)
w0, b0 = np.zeros((6, 14), F), np.zeros(14, F)
w1, b1 = np.zeros((14, 14), F), np.zeros(14, F)
w2, b2 = np.zeros((14, 1), F), np.zeros(1, F)
w0[0, 0] = F(1e38)
b0[0] = w1[0, 0] = w2[0, 0] = F(1)
m = {
    "dt": F(0.18),
    "substeps": 1,
    "state_lower": lo,
    "state_upper": hi,
    "target_lower": lo * F(0.3),
    "target_upper": hi * F(0.3),
    "center": x0,
    "scale": scale,
    "action_lower": ulo,
    "action_upper": uhi,
    "ir": {
        "nodes": [{"opcode": 0, "a": 0, "b": 0, "c": 0}],
        "outputs": [0] * 6,
        "symbols": 8,
    },
    "params": [w0, b0, w1, b1, w2, b2],
}
u = np.array([[0, 0], [-1, 0], [1, 0], [0, -1], [0, 1]], F)
x = np.repeat(x0[None, :], len(u), axis=0)
w = F(1) / (F(1) + np.exp(-F(1)))
c = m["dt"] * (F(1) - w)
score = (w + c) / (F(1) + c)
inv = F(1) / (F(1) + c)
lam = w * (F(1) - w) * inv * inv
assert np.isfinite(score) and F(0) < score < F(1)
with np.errstate(over="ignore"):
    endpoint = (lam * w0[0, 0]) / scale[0]
assert np.isposinf(endpoint)
assert pick(np.full(5, score, F), [True] * 5) == (0, score)
r = evaluate(m, x, u)
assert not r["valid"].any()
assert np.array_equal(r["value"], np.ones(5, F))
assert np.array_equal(r["dx"], np.zeros_like(x))
assert np.array_equal(r["du"], np.zeros_like(u))
assert np.array_equal(r["y"], x)
# Full oracle masks invalid gradients but its finite flag is forward-only.
# Frozen WGSL explicitly marks bad(x,false,dm,tm) at selected VJP failure;
# it MUST retain nominal winner, failure=1, and never descend/select another.
assert r["finite"].all()

# Origin in target: score-stage no valid candidate; no selected-VJP failure.
x_target = np.zeros_like(x)
r0 = evaluate(m, x_target, u)
assert not r0["valid"].any()
assert pick(r0["value"], r0["valid"]) is None
# Frozen no-initial default is bad(x,true,0,0), nominal, failure=0.
assert np.array_equal(r0["y"], x_target)
print("CPU adversaries passed: strict adjacent/tie, no-valid, selected invalid VJP")
