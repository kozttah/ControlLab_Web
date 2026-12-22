"""Generate small frozen critics for the synthetic WebGPU transport study."""

import itertools
import json
from pathlib import Path

import numpy as np

from control_lab.optimization.optimal_control.meshless_gpi import Network


def fit(d, m):
    rng = np.random.default_rng(731 + d)
    net = Network(d, 1, rng, hidden_layers=(16,))
    x = rng.uniform(-1, 1, (512, d))
    x[:128] *= 0.15
    actions = np.array(list(itertools.product((-1, 0, 1), repeat=m)))
    h = 0.1
    chain = d // m
    y = np.broadcast_to(x[:, None, :], (len(x), len(actions), d)).copy()
    for j in range(d):
        channel = j // chain
        end = (channel + 1) * chain
        factor = 1.0
        for k in range(1, min(4, end - j) + 1):
            factor *= h / k
            y[:, :, j] += factor * (actions[:, channel] if j + k == end else x[:, None, j + k])
    # Three fitted finite-horizon backups with a quadratic terminal penalty.
    for step in range(3):
        if step == 0:
            v = np.sum(y**2, axis=2)
            z = v / (1 + v)
        else:
            z = net.forward(y.reshape(-1, d) / 2)[0].reshape(y.shape[:2])
        z[np.max(np.abs(y), axis=2) <= 0.125] = 0
        c = h * (1 - z)
        targets = ((z + c) / (1 + c)).min(axis=1, keepdims=True)
        targets[np.max(np.abs(x), axis=1) <= 0.125] = 0
        for _ in range(30):
            net.epoch(x / 2, targets, 64, rng, lambda: False)
    return np.concatenate([p.ravel() for p in net.params]).tolist()


if __name__ == "__main__":
    weights = {d: fit(d, m) for d, m in [(6, 2), (12, 4), (20, 4)]}
    Path(__file__).with_name("critics.json").write_text(json.dumps(weights, allow_nan=False) + "\n")
