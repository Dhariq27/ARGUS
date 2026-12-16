"""A small, dependency-free LSTM (NumPy) for multi-horizon sequence classification.

Why NumPy instead of PyTorch: the model is tiny (one layer, ~16 hidden units,
16 weekly steps), trains in seconds on CPU, and avoids a multi-GB framework
dependency in the Docker image. Gradients are computed with explicit
back-propagation through time and verified by a finite-difference test
(tests/test_lstm.py).

Input  x: (batch, time, features)
Output p: (batch, horizons) - sigmoid probabilities, one per horizon.
Missing labels are masked out of the loss (a cutoff near the end of the data
has no observable 90-day outcome yet).
"""
from __future__ import annotations

import numpy as np


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


class NumpyLSTM:
    def __init__(self, n_features: int, hidden: int = 16, n_outputs: int = 3, seed: int = 0):
        rng = np.random.default_rng(seed)
        h = hidden
        s = 1.0 / np.sqrt(h)
        self.params = {
            "Wx": rng.uniform(-s, s, (n_features, 4 * h)),
            "Wh": rng.uniform(-s, s, (h, 4 * h)),
            "b": np.zeros(4 * h),
            "Wy": rng.uniform(-s, s, (h, n_outputs)),
            "by": np.zeros(n_outputs),
        }
        self.params["b"][h:2 * h] = 1.0     # forget-gate bias = 1 (standard trick for stable training)
        self.hidden = h
        self._adam_m = {k: np.zeros_like(v) for k, v in self.params.items()}
        self._adam_v = {k: np.zeros_like(v) for k, v in self.params.items()}
        self._t = 0

    # ---------------------------------------------------------------- forward
    def _forward(self, x: np.ndarray):
        p, h = self.params, self.hidden
        b, t, _ = x.shape
        hs = np.zeros((t + 1, b, h))
        cs = np.zeros((t + 1, b, h))
        cache = []
        for k in range(t):
            z = x[:, k, :] @ p["Wx"] + hs[k] @ p["Wh"] + p["b"]
            i, f, o = _sigmoid(z[:, :h]), _sigmoid(z[:, h:2 * h]), _sigmoid(z[:, 2 * h:3 * h])
            g = np.tanh(z[:, 3 * h:])
            cs[k + 1] = f * cs[k] + i * g
            hs[k + 1] = o * np.tanh(cs[k + 1])
            cache.append((i, f, o, g))
        logits = hs[t] @ p["Wy"] + p["by"]
        return _sigmoid(logits), (hs, cs, cache)

    def predict_proba(self, x: np.ndarray) -> np.ndarray:
        return self._forward(x)[0]

    def hidden_state(self, x: np.ndarray) -> np.ndarray:
        """Final hidden state - a learned summary of the billing trajectory."""
        return self._forward(x)[1][0][-1]

    # --------------------------------------------------------------- backward
    def loss_and_grads(self, x: np.ndarray, y: np.ndarray, mask: np.ndarray):
        p, h = self.params, self.hidden
        prob, (hs, cs, cache) = self._forward(x)
        eps = 1e-7
        denom = max(mask.sum(), 1.0)
        loss = -np.sum(mask * (y * np.log(prob + eps) + (1 - y) * np.log(1 - prob + eps))) / denom
        grads = {k: np.zeros_like(v) for k, v in p.items()}
        dlogits = (prob - y) * mask / denom
        t = x.shape[1]
        grads["Wy"] = hs[t].T @ dlogits
        grads["by"] = dlogits.sum(0)
        dh = dlogits @ p["Wy"].T
        dc = np.zeros_like(dh)
        for k in reversed(range(t)):
            i, f, o, g = cache[k]
            tc = np.tanh(cs[k + 1])
            do = dh * tc
            dc = dc + dh * o * (1 - tc ** 2)
            di, dg, df = dc * g, dc * i, dc * cs[k]
            dz = np.concatenate([di * i * (1 - i), df * f * (1 - f), do * o * (1 - o), dg * (1 - g ** 2)], axis=1)
            grads["Wx"] += x[:, k, :].T @ dz
            grads["Wh"] += hs[k].T @ dz
            grads["b"] += dz.sum(0)
            dh = dz @ p["Wh"].T
            dc = dc * f
        return float(loss), grads

    # ------------------------------------------------------------------- fit
    def fit(self, x: np.ndarray, y: np.ndarray, mask: np.ndarray, epochs: int = 40, batch: int = 256,
            lr: float = 0.01, seed: int = 0, clip: float = 5.0) -> list[float]:
        rng = np.random.default_rng(seed)
        n = len(x)
        history = []
        b1, b2 = 0.9, 0.999
        for _ in range(epochs):
            order = rng.permutation(n)
            ep_loss = 0.0
            for s in range(0, n, batch):
                idx = order[s:s + batch]
                loss, grads = self.loss_and_grads(x[idx], y[idx], mask[idx])
                ep_loss += loss * len(idx)
                norm = np.sqrt(sum((g ** 2).sum() for g in grads.values()))
                scale = min(1.0, clip / (norm + 1e-12))
                self._t += 1
                for k in self.params:
                    g = grads[k] * scale
                    self._adam_m[k] = b1 * self._adam_m[k] + (1 - b1) * g
                    self._adam_v[k] = b2 * self._adam_v[k] + (1 - b2) * g ** 2
                    mhat = self._adam_m[k] / (1 - b1 ** self._t)
                    vhat = self._adam_v[k] / (1 - b2 ** self._t)
                    self.params[k] -= lr * mhat / (np.sqrt(vhat) + 1e-8)
            history.append(ep_loss / n)
        return history
