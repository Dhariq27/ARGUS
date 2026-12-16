"""Finite-difference gradient check for the NumPy LSTM, plus a learnability smoke test."""
import numpy as np

from ml.prediction.lstm import NumpyLSTM


def test_gradients_match_finite_differences():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(5, 4, 3))
    y = rng.integers(0, 2, size=(5, 2)).astype(float)
    mask = np.ones_like(y)
    mask[0, 1] = 0  # masked label must not contribute
    m = NumpyLSTM(3, hidden=4, n_outputs=2, seed=3)
    _, grads = m.loss_and_grads(x, y, mask)
    eps = 1e-6
    for name, param in m.params.items():
        it = np.nditer(param, flags=["multi_index"])
        checked = 0
        while not it.finished and checked < 12:
            ix = it.multi_index
            old = param[ix]
            param[ix] = old + eps
            lp, _ = m.loss_and_grads(x, y, mask)
            param[ix] = old - eps
            lm, _ = m.loss_and_grads(x, y, mask)
            param[ix] = old
            num = (lp - lm) / (2 * eps)
            assert abs(num - grads[name][ix]) < 1e-5 + 1e-3 * abs(num), (name, ix, num, grads[name][ix])
            checked += 1
            it.iternext()


def test_lstm_learns_a_trend_signal():
    rng = np.random.default_rng(0)
    n, t = 600, 12
    slope = rng.choice([-1.0, 1.0], size=n)
    x = (slope[:, None] * np.linspace(0, 1, t)[None, :] + rng.normal(0, 0.3, (n, t)))[..., None]
    y = (slope > 0).astype(float)[:, None]
    m = NumpyLSTM(1, hidden=8, n_outputs=1, seed=0)
    hist = m.fit(x, y, np.ones_like(y), epochs=25, batch=64, lr=0.02)
    acc = ((m.predict_proba(x)[:, 0] > 0.5) == (y[:, 0] > 0.5)).mean()
    assert hist[-1] < hist[0]
    assert acc > 0.9
