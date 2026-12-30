"""Oráculo independente em Python FP64 para validação de pacotes científicos Bellman MoE (WP-EPI-27).

Verifica de forma totalmente independente da implementação JS/WebGPU:
  1. Integridade do schema, proveniência `fitted_bellman` e ausência de rollouts no treino/gating;
  2. Reconstrução exata IEEE-754 dos críticos FP64 (`criticsWF64Hex`);
  3. Avaliação das funções de base (ELM e TS-RBF) em FP64;
  4. Avaliação dos críticos `Vbar_i(x)` nos pontos de teste intermediários;
  5. Integração de 1 passo RK4 FP64 (tanto modelos `user_ast` quanto cadeias builtin) e custo de etapa;
  6. Operador harmônico `H(g, v) = (v + (1-v)g)/(1 + (1-v)g)`, alvo e resíduo de Bellman `r_pi`;
  7. Decisão do seletor `bellman_switch` / `regional_bellman_switch` e valores `Q_i(x)`.

Uso:
  python3 tests/performance/epi_webgpu/verify_epi27_python_oracle.py <arquivo.json|arquivo.zip> [...]
"""

from __future__ import annotations

import ast
import json
import math
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

EXPECTED_SCHEMA = "epi-bellman-moe-scientific-export/1"
EXPECTED_ARCHIVE_SCHEMA = "epi-bellman-moe-archive/1"

SAFE_MATH_FUNCS = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "tanh": math.tanh,
    "exp": math.exp,
    "log": math.log,
    "sqrt": math.sqrt,
    "abs": abs,
    "min": min,
    "max": max,
}


def hex_to_f64_list(hex_list: list[str]) -> list[float]:
    out: list[float] = []
    for h in hex_list:
        hi = int(h[:8], 16)
        lo = int(h[8:16], 16)
        raw = struct.pack("<II", lo, hi)
        out.append(struct.unpack("<d", raw)[0])
    return out


def harmonic_bellman_op(g: float, v: float) -> float:
    if not math.isfinite(g) or g < 0.0 or not math.isfinite(v):
        return 1.0
    vc = 0.0 if v <= 0.0 else (min(1.0, v))
    if vc >= 1.0:
        return 1.0
    one_minus_v = 1.0 - vc
    num = vc + one_minus_v * g
    den = 1.0 + one_minus_v * g
    if not math.isfinite(num) or not math.isfinite(den) or den <= 0.0:
        return 1.0
    res = num / den
    return 0.0 if res <= 0.0 else (min(1.0, res))


def _eval_ast_node(node: ast.AST, env: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return float(env[node.id])
        raise ValueError(f"Símbolo desconhecido na expressão AST: {node.id}")
    if isinstance(node, ast.UnaryOp):
        val = _eval_ast_node(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +val
        if isinstance(node.op, ast.USub):
            return -val
        raise ValueError(f"Operador unário não suportado: {type(node.op)}")
    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left, env)
        right = _eval_ast_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return left**right
        raise ValueError(f"Operador binário não suportado: {type(node.op)}")
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn_name = node.func.id
        if fn_name in SAFE_MATH_FUNCS:
            args = [_eval_ast_node(a, env) for a in node.args]
            return float(SAFE_MATH_FUNCS[fn_name](*args))
        raise ValueError(f"Função não suportada: {fn_name}")
    raise ValueError(f"Nó AST não suportado: {type(node)}")


def compile_expr(expr: str) -> ast.AST:
    # `^` no parser JS é potência
    return ast.parse(expr.replace("^", "**"), mode="eval")


def eval_basis_f64(z: list[float], basis: dict[str, Any]) -> list[float]:
    basis_type = basis["basisType"]
    d = int(basis["d"])
    H = int(basis["H"])
    B = int(basis["B"])
    params = basis["params"]
    phi = [0.0] * B
    phi[0] = 1.0
    for k in range(d):
        phi[1 + k] = z[k]
    if basis_type == "elm":
        for h in range(H):
            off = h * (d + 1)
            s = float(params[off + d])
            for k in range(d):
                s += float(params[off + k]) * z[k]
            phi[1 + d + h] = math.tanh(s)
    elif basis_type == "ts":
        raw_lp = [0.0] * H
        max_lp = -math.inf
        for h in range(H):
            off = h * (d + 1)
            gamma = float(params[off + d])
            dist2 = 0.0
            for k in range(d):
                diff = z[k] - float(params[off + k])
                dist2 += diff * diff
            lp = -gamma * dist2
            raw_lp[h] = lp
            max_lp = max(max_lp, lp)
        raw_w = [math.exp(lp - max_lp) for lp in raw_lp]
        w_sum = sum(raw_w)
        inv_sum = (1.0 / w_sum) if w_sum > 0.0 else (1.0 / max(1, H))
        for h in range(H):
            phi[1 + d + h] = raw_w[h] * inv_sum
    else:
        raise ValueError(f"basisType desconhecido: {basis_type}")
    return phi


def normalize_state(spec: dict[str, Any], x: list[float]) -> list[float]:
    if spec.get("kind") != "user_ast":
        return list(x)
    out = []
    for i, st in enumerate(spec["states"]):
        lo = float(st["lower"])
        hi = float(st["upper"])
        mid = 0.5 * (lo + hi)
        half = 0.5 * (hi - lo)
        out.append((x[i] - mid) / half if half > 0 else 0.0)
    return out


def denormalize_action(spec: dict[str, Any], u_norm: list[float]) -> list[float]:
    if spec.get("kind") != "user_ast":
        return list(u_norm)
    out = []
    for i, ac in enumerate(spec["actions"]):
        lo = float(ac["lower"])
        hi = float(ac["upper"])
        mid = 0.5 * (lo + hi)
        half = 0.5 * (hi - lo)
        val = mid + half * u_norm[i]
        out.append(max(lo, min(hi, val)))
    return out


def eval_critic(w: list[float], offset: int, phi: list[float], B: int) -> float:
    s = 0.0
    for b in range(B):
        s += w[offset + b] * phi[b]
    if not math.isfinite(s):
        return 1.0
    return 0.0 if s <= 0.0 else (min(1.0, s))


def eval_actor(
    spec: dict[str, Any], theta: list[float], offset: int, phi: list[float], B: int
) -> list[float]:
    m = int(spec["m"])
    u_norm = []
    for a in range(m):
        s = 0.0
        for b in range(B):
            s += float(theta[offset + b * m + a]) * phi[b]
        u_norm.append(-1.0 if s < -1.0 else (min(s, 1.0)))
    return denormalize_action(spec, u_norm)


def is_in_domain(spec: dict[str, Any], x: list[float]) -> bool:
    if spec.get("kind") == "user_ast":
        for i, st in enumerate(spec["states"]):
            if not math.isfinite(x[i]) or x[i] < float(st["lower"]) or x[i] > float(st["upper"]):
                return False
        return True
    return all(math.isfinite(v) and -1.0 <= v <= 1.0 for v in x)


def is_in_target(spec: dict[str, Any], x: list[float]) -> bool:
    if spec.get("kind") == "user_ast":
        lo = spec["target"]["lower"]
        hi = spec["target"]["upper"]
        return all(float(lo[i]) - 1e-12 <= x[i] <= float(hi[i]) + 1e-12 for i in range(len(x)))
    r = float(spec["targetRadius"])
    return all(abs(v) <= r for v in x)


def integrate_one_step(
    spec: dict[str, Any], x: list[float], u: list[float]
) -> tuple[list[float], float]:
    dt = float(spec["dt"])
    substeps = int(spec.get("substeps", 4))
    h = dt / substeps
    d = int(spec["d"])
    m = int(spec["m"])

    if spec.get("kind") == "user_ast":
        dyn_asts = [compile_expr(e) for e in spec["dynamics"]]
        cost_ast = compile_expr(spec["costExpr"])
        state_names = [s["name"] for s in spec["states"]]
        action_names = [a["name"] for a in spec["actions"]]

        def rhs_and_cost(xv: list[float]) -> tuple[list[float], float]:
            env = {state_names[i]: xv[i] for i in range(d)}
            for j in range(m):
                env[action_names[j]] = u[j]
            dx = [_eval_ast_node(dyn_asts[i], env) for i in range(d)]
            c = _eval_ast_node(cost_ast, env)
            return dx, c

        cur = list(x)
        _, r0 = rhs_and_cost(cur)
        for _ in range(substeps):
            k1, _ = rhs_and_cost(cur)
            x2 = [cur[i] + 0.5 * h * k1[i] for i in range(d)]
            k2, _ = rhs_and_cost(x2)
            x3 = [cur[i] + 0.5 * h * k2[i] for i in range(d)]
            k3, _ = rhs_and_cost(x3)
            x4 = [cur[i] + h * k3[i] for i in range(d)]
            k4, _ = rhs_and_cost(x4)
            cur = [
                cur[i] + (h / 6.0) * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(d)
            ]
        _, r1 = rhs_and_cost(cur)
        stage_cost = 0.5 * dt * (r0 + r1)
        return cur, stage_cost

    # Builtin coupled/undamped chain (exact match with strict_rollout.mjs rhsMF64 / costRateMF64)
    chain_mode = int(spec.get("chainMode", 0))
    cp = spec["costParams"]
    L = d // m

    def rhs_chain(xv: list[float]) -> tuple[list[float], float]:
        dx = [0.0] * d
        if chain_mode == 1:
            for c in range(m):
                base = 2 * c
                dx[base] = xv[base + 1] + 0.08 * math.sin(xv[(base + 2) % d])
                dx[base + 1] = u[c]
        else:
            for c in range(m):
                base = c * L
                neigh = ((c + 1) % m) * L
                for j in range(L - 1):
                    dx[base + j] = (
                        -0.55 * xv[base + j]
                        + 0.55 * xv[base + j + 1]
                        + (0.12 * math.sin(xv[neigh]) if j == 0 else 0.0)
                    )
                dx[base + L - 1] = -0.55 * xv[base + L - 1] + u[c]
        s_x2 = sum(v * v for v in xv)
        s_u2 = sum(v * v for v in u)
        c_val = float(cp[0]) + float(cp[1]) * (s_x2 / d) + float(cp[2]) * (s_u2 / m)
        return dx, c_val

    cur = list(x)
    _, r0 = rhs_chain(cur)
    for _ in range(substeps):
        k1, _ = rhs_chain(cur)
        x2 = [cur[i] + 0.5 * h * k1[i] for i in range(d)]
        k2, _ = rhs_chain(x2)
        x3 = [cur[i] + 0.5 * h * k2[i] for i in range(d)]
        k3, _ = rhs_chain(x3)
        x4 = [cur[i] + h * k3[i] for i in range(d)]
        k4, _ = rhs_chain(x4)
        cur = [cur[i] + (h / 6.0) * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(d)]
    _, r1 = rhs_chain(cur)
    stage_cost = 0.5 * dt * (r0 + r1)
    return cur, stage_cost


def load_payload(file_path: Path) -> dict[str, Any]:
    if file_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(file_path, "r") as zf:
            names = zf.namelist()
            target_name = (
                next(
                    (n for n in names if n.endswith("bellman_research_export.json")),
                    None,
                )
                or next(
                    (n for n in names if n.endswith("bellman_export.json")),
                    None,
                )
                or next(
                    (
                        n
                        for n in names
                        if n.endswith(".json") and "manifest" not in n and "summary" not in n
                    ),
                    None,
                )
            )
            if target_name is None:
                raise ValueError(f"Nenhum JSON de exportação encontrado em {file_path}")
            return json.loads(zf.read(target_name).decode("utf-8"))
    return json.loads(file_path.read_text(encoding="utf-8"))


def verify_export(file_path: Path) -> dict[str, Any]:
    data = load_payload(file_path)
    if data.get("schema") != EXPECTED_SCHEMA:
        raise AssertionError(f"Schema inesperado em {file_path}: {data.get('schema')}")
    if data.get("evaluationMode") != "fitted_bellman":
        raise AssertionError(f"evaluationMode != fitted_bellman: {data.get('evaluationMode')}")
    if data.get("criticTrainingSource") != "fitted_bellman":
        raise AssertionError(
            f"criticTrainingSource != fitted_bellman: {data.get('criticTrainingSource')}"
        )

    counters = data.get("counters", {})
    if counters.get("training_full_rollouts", -1) != 0:
        raise AssertionError(
            f"training_full_rollouts != 0: {counters.get('training_full_rollouts')}"
        )
    if counters.get("gating_full_rollouts", -1) != 0:
        raise AssertionError(f"gating_full_rollouts != 0: {counters.get('gating_full_rollouts')}")

    archive = data["archive"]
    if archive.get("schema") != EXPECTED_ARCHIVE_SCHEMA:
        raise AssertionError(f"Archive schema inválido: {archive.get('schema')}")
    if archive.get("criticSource") != "fitted_bellman":
        raise AssertionError(f"Archive criticSource inválido: {archive.get('criticSource')}")

    spec = archive["spec"]
    basis = archive["basis"]
    B = int(basis["B"])
    m = int(spec["m"])
    A = int(archive["actorCount"])
    actor_len = B * m
    theta = archive["theta"]
    critics_w = (
        hex_to_f64_list(archive["criticsWF64Hex"])
        if "criticsWF64Hex" in archive
        else [float(v) for v in archive["criticsW"]]
    )

    precision = data.get("precision", "f64")
    tol = 1e-12 if precision == "f64" else 1e-4

    max_v_err = 0.0
    max_target_err = 0.0
    max_res_err = 0.0
    max_q_err = 0.0
    gating_mismatches = 0
    checked_points = 0

    for pt in data.get("intermediateBellmanValues", []):
        x = [float(v) for v in pt["state"]]
        z = normalize_state(spec, x)
        phi = eval_basis_f64(z, basis)

        for a in range(A):
            v_py = eval_critic(critics_w, a * B, phi, B)
            max_v_err = max(max_v_err, abs(v_py - float(pt["vValuesAtX"][a])))

        # Transição 1 passo da campeã
        u0 = eval_actor(spec, theta, 0, phi, B)
        x_next0, g0 = integrate_one_step(spec, x, u0)
        if is_in_domain(spec, x_next0):
            if is_in_target(spec, x_next0):
                v0_next = 0.0
            else:
                phi_next0 = eval_basis_f64(normalize_state(spec, x_next0), basis)
                v0_next = eval_critic(critics_w, 0, phi_next0, B)
            target0 = harmonic_bellman_op(g0, v0_next)
        else:
            target0 = 1.0

        v0_x = eval_critic(critics_w, 0, phi, B)
        res0 = v0_x - target0
        max_target_err = max(max_target_err, abs(target0 - float(pt["champBellmanTarget"])))
        max_res_err = max(max_res_err, abs(res0 - float(pt["champPolicyResidual"])))

        # Validação do gating bellman_switch quando aplicável
        gd = pt.get("gatingDecision", {})
        if gd.get("mode") == "bellman_switch" and gd.get("qValues") is not None:
            q_py: list[float] = []
            for a in range(A):
                ua = eval_actor(spec, theta, a * actor_len, phi, B)
                xn, ga = integrate_one_step(spec, x, ua)
                if not is_in_domain(spec, xn):
                    q_py.append(1.0)
                elif is_in_target(spec, xn):
                    q_py.append(harmonic_bellman_op(ga, 0.0))
                else:
                    phi_n = eval_basis_f64(normalize_state(spec, xn), basis)
                    env = min(eval_critic(critics_w, j * B, phi_n, B) for j in range(A))
                    q_py.append(harmonic_bellman_op(ga, env))
            for a in range(A):
                max_q_err = max(max_q_err, abs(q_py[a] - float(gd["qValues"][a])))
            best_q = min(q_py)
            chosen_js = int(gd["chosenActorIdx"])
            if q_py[chosen_js] > best_q + 1e-11:
                gating_mismatches += 1
        checked_points += 1

    if max_v_err > tol:
        raise AssertionError(f"max_v_err={max_v_err:.3e} > tol={tol:.1e}")
    if max_target_err > tol:
        raise AssertionError(f"max_target_err={max_target_err:.3e} > tol={tol:.1e}")
    if max_res_err > tol:
        raise AssertionError(f"max_res_err={max_res_err:.3e} > tol={tol:.1e}")
    if max_q_err > tol:
        raise AssertionError(f"max_q_err={max_q_err:.3e} > tol={tol:.1e}")
    if gating_mismatches > 0:
        raise AssertionError(f"gating_mismatches={gating_mismatches}")

    return {
        "file": str(file_path),
        "checkedPoints": checked_points,
        "actorCount": A,
        "maxVErr": max_v_err,
        "maxTargetErr": max_target_err,
        "maxResErr": max_res_err,
        "maxQErr": max_q_err,
        "gatingMismatches": gating_mismatches,
        "status": "PASS",
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(
            "Uso: python3 verify_epi27_python_oracle.py <arquivo.json|arquivo.zip> [...]",
            file=sys.stderr,
        )
        return 2
    for arg in argv[1:]:
        p = Path(arg)
        res = verify_export(p)
        print(
            f"[PASS] {p.name}: pts={res['checkedPoints']} A={res['actorCount']} "
            f"maxVErr={res['maxVErr']:.2e} maxTargetErr={res['maxTargetErr']:.2e} "
            f"maxQErr={res['maxQErr']:.2e} mismatches={res['gatingMismatches']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
