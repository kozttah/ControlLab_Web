"""Anchor-checked reuse of accepted R80 source prelude and composition handoff."""

from pathlib import Path
import importlib.util
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = ROOT / "tests/performance/webgpu_rva_actor_quality"


def ancestor():
    spec = importlib.util.spec_from_file_location("_rb_derive_ancestor", OLD / "derive.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rep(s, a, b):
    return ancestor().rep(s, a, b)


def dynamic_layout(rows):
    return ancestor().dynamic_layout(rows)


def r2_native():
    return ancestor().r2_native()


def compose_native():
    base = ancestor().compose_native()
    base = base[: base.index("export function createR80Observer(")]
    # Reuse only handoff seal checks and source role names; the actor-specific
    # dispatch/bind inventory is independent and compared exactly in RB code.
    return base + (HERE / "rb_native_stream.mjs").read_text()


# A4 bounded metadata. These are literal public identifiers, never a runtime
# regex or a raw exception message. Unexpected values collapse to "other".
COMPOSE_CHECKS = frozenset(
    (
        "B_absent_R",
        "ND",
        "RB",
        "absent_regression",
        "actor_actual_order",
        "actor_audit_mode",
        "actor_epoch_encoder",
        "actor_epoch_timeout",
        "actor_init_original_rng",
        "actor_init_upload_only",
        "actor_range",
        "actor_rb_audit_post",
        "actor_resident_epoch",
        "actor_roles",
        "actor_staged_checkpoint",
        "actual_actor_boundary",
        "actual_actor_commit_link",
        "actual_actor_counters",
        "actual_actor_epochs",
        "actual_compose_admission",
        "actual_composed_fault",
        "actual_composed_source_result",
        "actual_final_published_after_seal",
        "actual_handoff_counters",
        "actual_incomplete_source_refusal",
        "actual_live_refusals",
        "actual_order_bytes",
        "actual_order_uploads",
        "actual_rb_boundary",
        "actual_software_opt_in",
        "adam_skip_retain",
        "all_vjp",
        "all_zero_no_mutation",
        "arrival_timeout",
        "audit",
        "audit_order",
        "b_norm",
        "b_only_row_regression",
        "b_row_loss",
        "bad_pack",
        "batch_finite",
        "batch_loss_sum",
        "bind",
        "block_timeout",
        "browser_timeout",
        "canary_diagnostic",
        "canary_upload_hashes",
        "cancel_no_second_epoch",
        "canonical_R_zero",
        "check",
        "clock",
        "close",
        "closed",
        "combined_batch_gradient",
        "compile_info",
        "compile_preflight_proof",
        "complete_critic_for_actor",
        "compose_allocation_roster",
        "compose_cleanup_and_closed_source",
        "compose_cleanup_exact",
        "compose_committed_source",
        "compose_critic_boundary",
        "compose_critic_progress",
        "compose_exact_bindings",
        "compose_native_errors",
        "compose_new_count",
        "compose_pipeline_roster",
        "compose_source_identity",
        "compose_source_identity_immutable",
        "compose_source_reservation",
        "compose_source_state",
        "compose_success_state",
        "composed_modeled_reserve",
        "composed_source_kernel_counts",
        "copy",
        "critic_far_mask",
        "critic_mask_exact",
        "critic_orig_mask",
        "critic_pin_size",
        "critic_reference_mask",
        "dedicated_software",
        "destroy",
        "device",
        "device_destroy",
        "diagnostic_enums",
        "dispatch",
        "domain_exit",
        "du",
        "du_used_error",
        "duplicate_role",
        "encoder",
        "epoch_event_boundary",
        "exact_composed_source_work",
        "exec",
        "fault_device_close_count",
        "fault_full_cleanup",
        "fault_no_partial_commit",
        "fault_no_source_teacher_write",
        "fault_prior_actor_checkpoint",
        "final",
        "finalVjp",
        "finite",
        "fp64",
        "frozen_composed_roster",
        "full_source_before_composition",
        "gate_failure",
        "greedy",
        "handoff_copy_count",
        "handoff_dispatch_count",
        "handoff_encoder_count",
        "handoff_event",
        "handoff_map",
        "handoff_native_ops",
        "handoff_no_host_data_upload",
        "handoff_range",
        "handoff_real_bytes",
        "handoff_real_map_bytes",
        "handoff_submit_order",
        "handoff_unmap",
        "hi_lo_hash",
        "hidden_k",
        "independent_receipt",
        "indirect",
        "initial32_hash",
        "json",
        "last_cleanup",
        "live_frozen_source",
        "loss_profile",
        "map",
        "modeled_cap",
        "module",
        "native_actor_binding",
        "native_actor_buffer",
        "native_finite_flag",
        "native_handoff_callback",
        "native_held_sentinel",
        "native_tail_counts",
        "native_teacher_score",
        "network_sha256",
        "new",
        "no_actor_pre_fault",
        "no_proposal",
        "no_source_or_teacher_host_write",
        "no_unresolved",
        "nontrivial_B_gradient",
        "nonunit_physical_command",
        "observed_adam_clock",
        "one_device_close",
        "order",
        "ordered32",
        "other",
        "pack",
        "pack_clock_mode",
        "pack_finite",
        "pack_fixed",
        "pack_gap_bound",
        "pack_tail",
        "pair_identity",
        "parallel",
        "partial_length",
        "pass",
        "permutation",
        "physical_command",
        "physical_hash",
        "pipeline",
        "pipelines",
        "preflight_or_receipt",
        "preseal_fail_before_actor",
        "prior",
        "private_invocation",
        "python_after_scalar",
        "python_before_scalar",
        "range",
        "raw_hash",
        "rb_actor_checkpoint",
        "rb_actor_counts",
        "rb_actual_audit",
        "rb_actual_commit_link",
        "rb_actual_fault",
        "rb_actual_fault_atomic",
        "rb_actual_pack",
        "rb_allocation_count",
        "rb_allocation_exact",
        "rb_bias_correction",
        "rb_bundle_and_fixture_pin",
        "rb_cleanup_exact",
        "rb_compact_actual_pre",
        "rb_core_identity",
        "rb_epoch_encoder_count",
        "rb_exact_bindings",
        "rb_exact_epoch_chronology",
        "rb_fault_prior_retained",
        "rb_final_seal",
        "rb_handoff_counts",
        "rb_identity_weights_source",
        "rb_initial_network",
        "rb_initial_order",
        "rb_native_clock",
        "rb_native_compiles",
        "rb_native_epoch",
        "rb_native_numeric_link",
        "rb_native_order",
        "rb_native_pre_callback",
        "rb_native_progress",
        "rb_native_roster",
        "rb_natural_epoch",
        "rb_natural_two_epoch",
        "rb_negative_actual_nan",
        "rb_negative_cleanup",
        "rb_negative_copy",
        "rb_negative_corrections",
        "rb_negative_device_destroy",
        "rb_negative_device_error",
        "rb_negative_dispatch",
        "rb_negative_encoder",
        "rb_negative_lane",
        "rb_negative_native_writes",
        "rb_negative_progress",
        "rb_negative_resident",
        "rb_negative_submit",
        "rb_negative_writes",
        "rb_no_epoch_allocation",
        "rb_no_lost_readback",
        "rb_no_next_cancel_epoch",
        "rb_one_device_close",
        "rb_order_packet",
        "rb_original_order",
        "rb_pipeline_order",
        "rb_post_handoff_callback",
        "rb_pre_post_seal_exact",
        "rb_progress_initial",
        "rb_published_after_seal",
        "rb_role_unique",
        "rb_source_ids",
        "rb_source_teacher_immutable",
        "rb_staged",
        "rb_stream_order",
        "rb_stream_sha",
        "rb_success_state",
        "receipt_bound",
        "receipt_size",
        "regret95",
        "represented",
        "represented_hash",
        "residual_hash",
        "resolved",
        "roster",
        "row_finite_reserved",
        "rvt_old_fixture",
        "safe",
        "same_device_allocation",
        "same_device_encoder",
        "same_device_native_compiles",
        "same_device_submit",
        "same_device_write",
        "scope",
        "sign_disagreement",
        "source_buffer_cleanup",
        "source_final_frozen",
        "source_history",
        "source_history_entry",
        "source_ids",
        "source_initial",
        "source_native_pack",
        "source_native_witness",
        "source_teacher_progress",
        "source_trainer_counts",
        "source_unchanged_during_actor",
        "split32_hash",
        "stale",
        "stock_invalid",
        "submit",
        "sync_pipeline",
        "teacher_native_pre_post",
        "terminal",
        "times",
        "transport",
        "two_epochs",
        "typed_hash",
        "unmap",
        "unresolved",
        "update",
        "vant",
        "worker_event",
        "worker_result",
        "write",
        "zero_hinge",
    )
)
COMPOSE_STAGES = frozenset(
    (
        "admission",
        "reserve_preflight",
        "source_open",
        "critic_block",
        "critic_final",
        "source_lease",
        "lease_check",
        "reserve_actual",
        "handoff_init",
        "preseal",
        "begin",
        "descriptor",
        "descriptor_identity",
        "descriptor_layout",
        "witness_hash",
        "handoff_pre_callback",
        "input_bytes",
        "input_hash",
        "transfer",
        "actor_init",
        "actor_init_check",
        "epoch_begin",
        "epoch_ticket",
        "epoch_order",
        "epoch_train",
        "epoch_result",
        "epoch_audit",
        "epoch_commit",
        "epoch_commit_check",
        "epoch_gradient_hash",
        "epoch_status",
        "epoch_boundary_callback",
        "epoch_progress_callback",
        "postseal",
        "handoff_post_callback",
        "finish",
        "finish_check",
        "final_progress_callback",
        "lease_exit",
        "cleanup",
        "complete",
        "other",
    )
)
WORKER_STAGES = frozenset(
    (
        "adapter",
        "pyodide",
        "resident_training",
        "compose",
        "complete",
        "boot",
        "start",
        "browser_timeout",
        "block_timeout",
        "actor_epoch_timeout",
        "transport",
        "worker_event",
        "other",
    )
)
COMPOSE_REASONS = frozenset(
    (
        "cancelled",
        "timeout",
        "device_lost",
        "closed",
        "invalid_readback",
        "resource_limit",
        "unsupported_profile",
        "adapter_unavailable",
        "software_refused",
        "compute_failed",
        "numerically_uncertain",
        "gate_failure",
        "other",
    )
)
ACTOR_STATES = frozenset(
    (
        "absent",
        "ready",
        "active",
        "awaiting_post_seal",
        "complete",
        "aborted",
        "closed",
        "other",
    )
)
CALLBACKS = frozenset(("onHandoff", "onActorBoundary", "onActorProgress", "other"))
ACTOR_STATUS = frozenset(("complete", "failed", "other"))


def enum_value(value, choices):
    return value if type(value) is str and value in choices else "other"


def count_value(value):
    return value if type(value) is int and 0 <= value <= 2 else None


def counts_value(value):
    if type(value) is not dict:
        return None
    start, done = count_value(value.get("started")), count_value(value.get("completed"))
    return (
        dict(started=start, completed=done)
        if start is not None and done is not None and done <= start
        else None
    )


def safe_compose_diagnostic(value):
    if type(value) is not dict:
        return None
    reason = value.get("reason")
    return dict(
        stage=enum_value(value.get("stage"), COMPOSE_STAGES),
        actorEpoch=count_value(value.get("actorEpoch")),
        status=enum_value(value.get("status"), ACTOR_STATUS),
        reason=None if reason is None else enum_value(reason, COMPOSE_REASONS),
        actorState=enum_value(value.get("actorState"), ACTOR_STATES),
        committed=count_value(value.get("committed")),
        trainedEpochs=count_value(value.get("trainedEpochs")),
        **{k: counts_value(value.get(k)) for k in ("handoffs", "actorBoundaries", "actorProgress")},
        cleanupFailed=value.get("cleanupFailed")
        if type(value.get("cleanupFailed")) is bool
        else None,
    )


def safe_callback(value):
    if type(value) is not dict:
        return None
    return dict(
        name=enum_value(value.get("name"), CALLBACKS),
        label=enum_value(value.get("label"), COMPOSE_CHECKS),
    )


def safe_host(value):
    if type(value) is not dict:
        return None
    return dict(
        kind=enum_value(value.get("kind"), {"actor", "update", "final", "other"}),
        epoch=count_value(value.get("epoch")),
        label=enum_value(value.get("label"), COMPOSE_CHECKS),
    )


def a4_worker_diagnostic(body):
    # Activation only on the composed path; admission probes retain exact
    # inputs. Wrappers rethrow the original result without changing ACKs.
    anchor = 'import {trainPrivateRVARB as trainPrivateRVACompose} from "/gate/compose.js";'
    wrapper = r"""import {trainPrivateRVARB as diagnosedRB} from "/gate/compose.js";
let rbDiagnostic=null,rbCallback=null;
const rbChecks=new Set(LABELS),rbReasons=new Set(REASONS);
function rbFailLabel(e){
 const label=e instanceof GateError?e.label:e?.message;
 return rbChecks.has(label)?label:"other";
}
async function trainPrivateRVACompose(py,registry,raw,opt){
 if(typeof opt.onHandoff!=="function")return await diagnosedRB(py,registry,raw,opt);
 const diagnosed={...opt,diagnostic:true};
 for(const name of ["onHandoff","onActorBoundary","onActorProgress"]){
  const fn=opt[name];if(!fn)continue;
  const capture=e=>{rbCallback={name,label:rbFailLabel(e)};throw e;};
  diagnosed[name]=(...args)=>{
   try{const r=fn(...args);return r&&typeof r.then==="function"?r.catch(capture):r;}
   catch(e){return capture(e);}
  };
 }
 const result=await diagnosedRB(py,registry,raw,diagnosed);rbDiagnostic=result.diagnostic??null;return result;
}""".replace("LABELS", json.dumps(sorted(COMPOSE_CHECKS), separators=(",", ":"))).replace(
        "REASONS", json.dumps(sorted(COMPOSE_REASONS), separators=(",", ":"))
    )
    body = rep(body, anchor, wrapper)
    return rep(
        body,
        'kind:"complete",success:false,software,stage,reason:e?.reason??"gate_failure",check:e instanceof GateError?e.label:String(e?.message??"").match(/^[A-Za-z0-9 _/-]{1,64}$/)?.[0]??null',
        'kind:"complete",success:false,software,stage,reason:rbReasons.has(e?.reason)?e.reason:"gate_failure",check:rbFailLabel(e),rbDiagnostic,rbCallback',
    )


def worker_body():
    s = ancestor().worker_body()
    s = rep(
        s,
        'import {trainPrivateRVAR80 as trainPrivateRVACompose} from "/gate/compose.js";',
        'import {trainPrivateRVARB as trainPrivateRVACompose} from "/gate/compose.js";',
    )
    s = s.replace("createR80Observer(", "createRBObserver(").replace(
        "import {createR80Observer}", "import {createRBObserver}"
    )
    s = rep(
        s,
        'let composeTrace=false,actualWrites=[],actualReads=[],mode="lean",faultHit=false,actorFirst=false,layout=null,rows=1534,witnessSize=66560,auditBytes=448800,observer=null,expectedInit=null,orderHashes=null,witnessSeen=0;',
        'let composeTrace=false,actualWrites=[],actualReads=[],mode="lean",faultHit=false,actorFirst=false,layout=null,rows=1534,witnessSize=66560,auditBytes=0,observer=null,expectedInit=null,orderHashes=null,witnessSeen=0;',
    )
    s = s.replace(
        "optimal_webgpu_rva_r80_session as _f9c", "optimal_webgpu_rva_actor_terms_session as _f9c"
    )
    s = (
        s.replace("begin_rva_r80(", "begin_rva_terms(")
        .replace("rva_r80_status(", "rva_terms_status(")
        .replace("rva_r80_order_bytes(", "rva_terms_order_bytes(")
    )
    s = rep(s, "function setupPrivate(py){", "function setupPrivate(py,profile){")
    s = rep(
        s, "import json as _f9json\nfrom", 'import json as _f9json\n_f9_profile="${profile}"\nfrom'
    )
    s = s.replace("seed=_f9_seed,**_kwargs", "seed=_f9_seed,mode=_f9_profile,**_kwargs")
    s = rep(
        s, "registry=new PyProxyRegistry();setupPrivate(py);", "registry=new PyProxyRegistry();"
    )
    s = rep(
        s,
        'const fx=await fetch("/session_fixture.json").then(r=>r.json());mode=fx.compose_mode;',
        'const fx=await fetch("/session_fixture.json").then(r=>r.json());check(["B","RB"].includes(fx.lossProfile),"loss_profile");setupPrivate(py,fx.lossProfile);mode=fx.compose_mode;',
    )
    s = rep(
        s,
        "rows=fx.rows;witnessSize=40*rows+5200;auditBytes=448800+144*(rows-1534);",
        "rows=fx.rows;witnessSize=40*rows+5200;auditBytes=4*(168*rows+24*(24+9*338));",
    )
    s = rep(
        s,
        "const opt={capacity:C,maxBytes:CAP",
        "const opt={mode:fx.lossProfile,capacity:C,maxBytes:CAP",
    )
    s = s.replace("5472", "8272")
    s = rep(
        s,
        "createRBObserver(rows,layout,opt.audit,sourceIds,expectedInit,orderHashes);",
        "createRBObserver(rows,layout,opt.audit,sourceIds,expectedInit,orderHashes,fx.lossProfile);",
    )
    a = s.index("  onActorBoundary:async e=>{")
    z = s.index(" });\n check(seen===41", a)
    s = s[:a] + (HERE / "actor_boundary.mjs").read_text() + s[z:]
    a = s.index(' if(["bad_pre","cancel","bad_post"].includes(mode)){')
    z = s.index("\n}\nlet lastBlockStart=", a)
    s = s[:a] + (HERE / "actor_finish.mjs").read_text() + s[z:]
    # Distinct negative lanes are not part of the eight natural positive cells.
    s = rep(
        s,
        '["lean","audit","bad_pre","cancel","bad_post"].includes(mode)',
        '["lean","audit","cancel","device_loss","bad_pack"].includes(mode)',
    )
    s = rep(s, "[0,9,17,7,23,41].includes(fx.seed)", "[0,9].includes(fx.seed)")
    return a4_worker_diagnostic(s)
