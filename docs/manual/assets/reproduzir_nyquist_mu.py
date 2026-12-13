#!/usr/bin/env python3
"""Oráculo de Nyquist e desempenho robusto 2×2, sem dependências.

Os máximos em frequência são provados analiticamente no roteiro. Aqui as
comparações de norma são feitas pelos quadrados, com aritmética racional.
"""
from fractions import Fraction as Q
from math import sqrt

# g_i(s) = (a s + b)/(s+1), K=I, y = G(u+W d), d = Δu.
CHANNELS = ((2, 1), (3, 2))
W = Q(1, 4)
WU = Q(1, 10)
E2 = 1 + WU**2  # z=[e;W_U u], e=u
GAMMA_TIGHT = Q(55, 100)
GAMMA_OK = Q(59, 100)
ALPHA = Q(2, 3)


def freqs_at_ends():
    """Retorna os ganhos DC e de alta frequência de cada canal."""
    return [g for a, b in CHANNELS for g in (b, a)]


def nominal_poles():
    return [Q(-(1+b), 1+a) for a, b in CHANNELS]


def det_at_endpoint(index):
    return (1 + CHANNELS[0][index]) * (1 + CHANNELS[1][index])


def return_norm():
    return max(W*Q(g, 1+g) for g in freqs_at_ends())


def perf_norm2(delta):
    gain_factor = 1 + W * delta
    return max(E2 / (1 + gain_factor * g)**2 for g in freqs_at_ends())


def scaled_augmented_norm2(gamma, alpha):
    c2 = E2 / gamma**2
    return max(
        (alpha**2 + c2) * ((W * g / alpha)**2 + 1) / (1+g)**2
        for g in freqs_at_ends()
    )


def run():
    nominal = perf_norm2(0)
    witness = perf_norm2(-1)
    without_d = scaled_augmented_norm2(GAMMA_OK, Q(1))
    with_d = scaled_augmented_norm2(GAMMA_OK, ALPHA)
    stability = return_norm()
    assert all(p < 0 for p in nominal_poles())
    assert stability < 1
    assert nominal < GAMMA_TIGHT**2 < witness < GAMMA_OK**2
    assert with_d < 1 < without_d
    print(f"Polos nominais abertos: -1, -1; fechados: {', '.join(map(str, nominal_poles()))}")
    print(f"det(I+GK): DC={det_at_endpoint(1)}; alta frequência={det_at_endpoint(0)}")
    print(f"Norma do retorno: {float(stability):.9f}; raio de estabilidade: {1/stability}")
    print(f"Norma nominal r→z: {sqrt(nominal):.9f}")
    print(f"Norma com Δ=−I: {sqrt(witness):.9f} (refuta γ={float(GAMMA_TIGHT):.2f})")
    print(f"γ={float(GAMMA_OK):.2f}; teste sem escala: {sqrt(without_d):.9f}")
    print(f"γ={float(GAMMA_OK):.2f}; teste com escala física {ALPHA}: {sqrt(with_d):.9f}")


if __name__ == "__main__":
    run()
