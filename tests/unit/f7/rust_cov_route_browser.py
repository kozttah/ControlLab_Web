"""Published-shape Worker integration evidence for the COV13 F1/F7 boundary."""

from uuid import uuid4

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_optimal_control_transport import problem
from tests.unit.f6.test_rust_cov_gpi import fixture
from tests.unit.f6.test_rust_cov_sim import meshless


def send(h, op, p, engine="rust_wasm", **payload):
    if engine is not None:
        payload["engine"] = engine
    return h.rpc(
        dict(
            api_version="1.0",
            request_id=str(uuid4()),
            project_id="cov13-route",
            project_revision=0,
            operation="optimal_control." + op,
            payload=dict(problem=p, **payload),
            options={},
            timeout_policy={"hard_timeout_ms": 120000},
        )
    )


def result(response):
    assert response["error"] is None, response
    return response["result"]


def proven(response, count):
    r = result(response)
    p = r["engine_provenance"]
    assert p["execution_verified"] and p["executed_in_rust"], p
    assert p["operation_counts"][count] > 0, p
    return r


def test_grid_rollout_explicit_only(browser_harness):  # noqa: F811
    h = browser_harness
    p = problem(cost="1+x1^2").to_dict()
    s = proven(send(h, "solve", p), "rust_transport_tables")
    args = dict(solution_token=s["solution_token"], initial_state=[0.25], horizon=1, step=0.0625)
    legacy = result(send(h, "rollout", p, None, **args))
    assert "engine_provenance" not in legacy
    auto = result(send(h, "rollout", p, "auto", **args))
    assert not auto["engine_provenance"]["executed_in_rust"]
    accelerated = proven(send(h, "rollout", p, **args), "rust_sim_ok_rows")
    assert accelerated["engine_provenance"]["engine_effective"] == "hybrid"
    for key in ("times", "states", "actions", "stop_reason", "accumulated_cost"):
        assert accelerated[key] == legacy[key]


def test_both_gpi_and_explicit_diagnose(browser_harness):  # noqa: F811
    h = browser_harness
    for name in ("gpi", "direct_gpi"):
        p = fixture(variant=name).to_dict()
        s = proven(send(h, "meshless_train", p), "rust_actor_mlp_vjp_rows")
        snapshot = s["weights"]
        d = proven(send(h, "meshless_diagnose", p, weights=snapshot), "rust_sim_ok_rows")
        assert d["engine_provenance"]["engine_effective"] == "hybrid"
        legacy = result(send(h, "meshless_diagnose", p, None, weights=snapshot))
        assert d["diagnostic"]["runs"] == legacy["diagnostic"]["runs"]


def test_point_terminal_and_refusal(browser_harness):  # noqa: F811
    h = browser_harness
    p = problem(cost="1+x1^2").to_dict()
    p["target"] = dict(kind="point_lqr", point=[0.0])
    prep = result(send(h, "prepare", p))
    assert prep["target_lqr"]["rho"] > 0
    s = proven(send(h, "solve", p), "rust_terminal_rows")
    args = dict(solution_token=s["solution_token"], initial_state=[0.25], horizon=1, step=0.0625)
    proven(send(h, "rollout", p, **args), "rust_terminal_rows")
    invalid = dict(p, dynamics=["u+unknown_symbol"])
    r = send(h, "solve", invalid)
    assert r["result"] is None and r["error"]["code"] == "VALIDATION_ERROR", r


def test_harmonic_vi_frozen_actor_e(browser_harness):  # noqa: F811
    h = browser_harness
    p = fixture().to_dict()
    p["training_method"] = "harmonic_vi"
    p["training"].update(updates=3, warmup=0, block_size=1)
    p["actor_loss"] = {
        "pretrain": {"epochs": 0, "weights": {}},
        "refinement": {"epochs": 1, "weights": {"e": 0.7}},
        "horizon": 2,
    }
    critic = result(send(h, "meshless_train", p, phase="critic"))
    assert critic["critic_snapshot"]
    assert "diagnostic" not in critic
    actor = proven(
        send(h, "meshless_train", p, phase="actor", weights=critic["critic_snapshot"]),
        "rust_score_rk4_rows",
    )
    assert (
        actor["weights"]["critic_weights_hash"] == critic["critic_snapshot"]["critic_weights_hash"]
    )


def test_explicit_cancel_and_new_rollout_lease(browser_harness):  # noqa: F811
    h = browser_harness
    p = problem().to_dict()
    s = proven(send(h, "solve", p), "rust_transport_tables")
    args = dict(solution_token=s["solution_token"], initial_state=[0.25], horizon=1, step=0.0625)
    cancelled = h.page.evaluate(
        """async payload => {
          const req={api_version:"1.0",request_id:crypto.randomUUID(),project_id:"cov13-route",
            project_revision:0,operation:"optimal_control.rollout",payload,options:{},
            timeout_policy:{hard_timeout_ms:120000}};
          const out=app.client.execute(req,{commitOnSuccess:false});
          await new Promise(resolve=>setTimeout(resolve,0));
          const accepted=await app.client.cancel(req.request_id,{forceTerminate:true});
          return [accepted,await out];
        }""",
        dict(problem=p, engine="rust_wasm", **args),
    )
    assert cancelled[0] and cancelled[1]["error"]["code"] == "CANCELLED", cancelled
    stale = send(h, "rollout", p, **args)
    assert stale["error"]["parameters"]["requires_recalculation"]
    s = proven(send(h, "solve", p), "rust_transport_tables")
    args["solution_token"] = s["solution_token"]
    proven(send(h, "rollout", p, **args), "rust_sim_ok_rows")


def test_point_meshless_terminal_train_and_diagnose(browser_harness):  # noqa: F811
    h = browser_harness
    p = meshless(lqr=True).to_dict()
    p["actor_hidden_layers"] = [4]
    p["critic_hidden_layers"] = [4]
    p["training"] = dict(
        points=137, validation_points=14, updates=3, warmup=1, block_size=2, batch_size=32, seed=9
    )
    train = proven(send(h, "meshless_train", p), "rust_terminal_rows")
    diagnose = proven(
        send(h, "meshless_diagnose", p, weights=train["weights"]), "rust_terminal_rows"
    )
    assert diagnose["engine_provenance"]["operation_counts"]["rust_sim_ok_rows"] > 0
