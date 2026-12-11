"""Adaptadores RPC de dados, identificação e validação de modelos."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    ResourceLimitError,
    ValidationError,
    build_provenance,
)

from .models import (
    Dataset,
)
from .rpc_inputs import (
    _coerce_array,
    _opt_finite_float,
    _pick_param,
    _resolve_from_store_or_inline,
    _store_put_object,
)
from .rpc_support import (
    _build_rpc_response,
    _is_non_bool_int,
    _result_to_rpc_response,
)
from .serialization import restore_model


def _parse_int_range(raw: Any, *, name: str, min_val: int = 1) -> tuple[int, ...]:
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence) or len(raw) == 0:
        raise ValidationError(f"{name} deve ser uma lista não vazia de inteiros >= {min_val}.")
    out: list[int] = []
    for item in raw:
        if not _is_non_bool_int(item) or int(item) < min_val:
            raise ValidationError(
                f"Elemento inválido em {name}: {item!r} (esperado inteiro >= {min_val})."
            )
        out.append(int(item))
    return tuple(out)


def _handle_identification(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.identification import (
        DEFAULT_COND_WARN_THRESHOLD,
        DEFAULT_RANK_RTOL,
        check_persistence_of_excitation,
        fit_arx,
        fit_oe,
        fit_subspace,
        generate_prbs,
        preprocess_dataset,
        resolve_dataset_inputs,
        select_model_order,
        split_dataset,
        split_train_validation,
        validate_model,
    )

    payload = req["payload"]
    options = req["options"]
    op = req["operation"]

    if op == "identification.generate_prbs":
        n_samples_raw = payload.get("n_samples")
        if not _is_non_bool_int(n_samples_raw) or int(n_samples_raw) < 1:
            raise ValidationError(f"n_samples deve ser inteiro >= 1, recebido {n_samples_raw!r}.")
        n_samples = int(n_samples_raw)
        if n_samples > 100_000:
            raise ResourceLimitError(
                message=f"n_samples={n_samples} excede o limite seguro de 100000 amostras para PRBS.",
                parameters={"n_samples": n_samples, "max_samples": 100_000},
            )

        dt_raw = payload.get("dt", 0.1)
        if isinstance(dt_raw, bool) or not isinstance(
            dt_raw, (int, float, np.integer, np.floating)
        ):
            raise ValidationError(f"dt deve ser número real positivo finito, recebido {dt_raw!r}.")
        dt_prbs = float(dt_raw)
        if not math.isfinite(dt_prbs) or dt_prbs <= 0.0:
            raise ValidationError(f"dt deve ser número real positivo finito, recebido {dt_raw!r}.")

        reg_raw = payload.get(
            "register_length", payload.get("register_bits", payload.get("order", 9))
        )
        if not _is_non_bool_int(reg_raw):
            raise ValidationError(
                f"register_length deve ser inteiro em [2, 16], recebido {reg_raw!r}."
            )
        reg_len = int(reg_raw)

        clk_raw = payload.get("clock_divider", payload.get("clock_period", 1))
        if not _is_non_bool_int(clk_raw) or int(clk_raw) < 1:
            raise ValidationError(f"clock_divider deve ser inteiro >= 1, recebido {clk_raw!r}.")
        clk_div = int(clk_raw)

        n_ch_raw = payload.get("n_channels", 1)
        if not _is_non_bool_int(n_ch_raw) or not (1 <= int(n_ch_raw) <= 16):
            raise ValidationError(f"n_channels deve ser inteiro em [1, 16], recebido {n_ch_raw!r}.")
        n_channels = int(n_ch_raw)

        seed_raw = payload.get("seed")
        if seed_raw is not None and not _is_non_bool_int(seed_raw):
            raise ValidationError(f"seed deve ser inteiro ou null, recebido {seed_raw!r}.")
        seed_val: int | None = int(seed_raw) if seed_raw is not None else None

        if "levels" in payload and payload["levels"] is not None:
            raw_levels = payload["levels"]
            if (
                isinstance(raw_levels, (str, bytes))
                or not isinstance(raw_levels, Sequence)
                or len(raw_levels) != 2
                or any(
                    isinstance(v, bool) or not isinstance(v, (int, float, np.integer, np.floating))
                    for v in raw_levels
                )
            ):
                raise ValidationError(
                    "levels deve ser um par [low, high] de números reais finitos."
                )
            levels_pair = (float(raw_levels[0]), float(raw_levels[1]))
        else:
            amp_raw = payload.get("amplitude", 1.0)
            if isinstance(amp_raw, bool) or not isinstance(
                amp_raw, (int, float, np.integer, np.floating)
            ):
                raise ValidationError(
                    f"amplitude deve ser número real positivo finito, recebido {amp_raw!r}."
                )
            amp_val = float(amp_raw)
            if not math.isfinite(amp_val) or amp_val <= 0.0:
                raise ValidationError(
                    f"amplitude deve ser número real positivo finito, recebido {amp_raw!r}."
                )
            levels_pair = (-amp_val, amp_val)

        ds_id_raw = payload.get("dataset_id", "prbs_dataset")
        if not isinstance(ds_id_raw, str) or not ds_id_raw.strip():
            raise ValidationError("dataset_id deve ser string não vazia.")
        ds_id = ds_id_raw.strip()

        u_prbs = generate_prbs(
            n_samples,
            register_length=reg_len,
            clock_divider=clk_div,
            levels=levels_pair,
            n_channels=n_channels,
            seed=seed_val,
        )
        t_prbs = np.arange(n_samples, dtype=np.float64) * dt_prbs
        u_mat = u_prbs.reshape(-1, 1) if u_prbs.ndim == 1 else u_prbs
        y_zero: np.ndarray = np.zeros((n_samples, 1), dtype=np.float64)
        ds_prbs = Dataset(
            t=t_prbs,
            u=u_mat,
            y=y_zero,
            dt=dt_prbs,
            id=ds_id,
            provenance={
                "algorithm": "identification.generate_prbs",
                "register_length": reg_len,
                "clock_divider": clk_div,
                "levels": [levels_pair[0], levels_pair[1]],
                "n_channels": n_channels,
                "seed": seed_val,
            },
        )
        if store is not None:
            _store_put_object(store, req["project_id"], ds_prbs)

        result_prbs: dict[str, Any] = {
            "u": u_prbs.tolist(),
            "t": t_prbs.tolist(),
            "dt": dt_prbs,
            "n_samples": n_samples,
            "n_channels": n_channels,
            "register_length": reg_len,
            "clock_divider": clk_div,
            "levels": [levels_pair[0], levels_pair[1]],
            "seed": seed_val,
            "dataset": ds_prbs.to_dict(),
            "dataset_ref": {"id": ds_prbs.id, "revision": ds_prbs.revision},
        }
        return _build_rpc_response(
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            status="success",
            result=result_prbs,
            assumptions={
                "deterministic_lfsr": True,
                "register_length": reg_len,
                "clock_divider": clk_div,
                "dt": dt_prbs,
            },
            diagnostics={
                "n_samples": n_samples,
                "n_channels": n_channels,
                "period_samples": ((1 << reg_len) - 1) * clk_div,
            },
            provenance=build_provenance("identification.generate_prbs", seed=seed_val),
            warnings=[],
            error=None,
            fallback_algorithm=op,
        )

    if op == "identification.check_persistence_of_excitation":
        ds_pe = _resolve_from_store_or_inline(
            payload,
            inline_keys=("dataset",),
            ref_keys=("dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        u_pe: Any = ds_pe
        if u_pe is None:
            if payload.get("u") is None:
                raise ValidationError(
                    "check_persistence_of_excitation exige 'dataset' (ou 'dataset_ref') ou 'u'."
                )
            u_pe = _coerce_array(payload["u"], name="u")

        order_raw = payload.get("order")
        if not _is_non_bool_int(order_raw) or int(order_raw) < 1:
            raise ValidationError(f"order deve ser inteiro >= 1, recebido {order_raw!r}.")
        rtol_val = _opt_finite_float(
            payload, options, ("rank_rtol", "rtol"), default=DEFAULT_RANK_RTOL
        )
        cond_val = _opt_finite_float(
            payload, options, ("cond_warn_threshold",), default=DEFAULT_COND_WARN_THRESHOLD
        )
        assert rtol_val is not None and cond_val is not None
        res = check_persistence_of_excitation(
            u_pe,
            int(order_raw),
            rank_rtol=rtol_val,
            cond_warn_threshold=cond_val,
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.preprocess_dataset":
        ds_pre = _resolve_from_store_or_inline(
            payload,
            inline_keys=("dataset",),
            ref_keys=("dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        u_pre = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
        y_pre = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
        t_pre = (
            _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
        )
        detrend_mode = str(payload.get("detrend_mode", payload.get("detrend", "mean")))
        norm_raw = payload.get("normalize", payload.get("standardize", False))
        if not isinstance(norm_raw, bool):
            raise ValidationError("normalize/standardize deve ser booleano.")
        fit_stats_raw = payload.get(
            "fit_stats", payload.get("stats", payload.get("preprocessing_info"))
        )
        if fit_stats_raw is not None and not isinstance(fit_stats_raw, Mapping):
            raise ValidationError("fit_stats deve ser um objeto JSON (Mapping) ou null.")
        res = preprocess_dataset(
            dataset=ds_pre,
            u=u_pre,
            y=y_pre,
            t=t_pre,
            dt=payload.get("dt"),
            detrend_mode=detrend_mode,
            normalize=norm_raw,
            fit_stats=fit_stats_raw,
            allow_irregular_sampling=bool(payload.get("allow_irregular_sampling", False)),
            raise_on_error=False,
        )
        if res.status != "failure" and res.data is not None:
            pre_info = res.data["preprocessing_info"]
            enriched_pre = dict(res.data)
            enriched_pre["stats"] = pre_info
            enriched_pre["fit_stats"] = pre_info
            if store is not None and isinstance(enriched_pre.get("dataset"), Mapping):
                ds_obj = restore_model(enriched_pre["dataset"])
                _store_put_object(store, req["project_id"], ds_obj)
                enriched_pre["dataset_ref"] = {"id": ds_obj.id, "revision": ds_obj.revision}
            res = replace(res, data=enriched_pre)
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.split_train_validation":
        ds_sp = _resolve_from_store_or_inline(
            payload,
            inline_keys=("dataset",),
            ref_keys=("dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        u_sp = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
        y_sp = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
        t_sp = (
            _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
        )
        ratio_val = _opt_finite_float(
            payload, options, ("train_ratio", "train_fraction"), default=0.7
        )
        assert ratio_val is not None
        n_tr_raw = payload.get("n_train")
        n_va_raw = payload.get("n_val")
        if n_tr_raw is not None and not _is_non_bool_int(n_tr_raw):
            raise ValidationError(f"n_train deve ser inteiro >= 1, recebido {n_tr_raw!r}.")
        if n_va_raw is not None and not _is_non_bool_int(n_va_raw):
            raise ValidationError(f"n_val deve ser inteiro >= 1, recebido {n_va_raw!r}.")
        detrend_mode = str(payload.get("detrend_mode", payload.get("detrend", "none")))
        norm_raw = payload.get("normalize", payload.get("standardize", False))
        if not isinstance(norm_raw, bool):
            raise ValidationError("normalize/standardize deve ser booleano.")
        res = split_train_validation(
            dataset=ds_sp,
            u=u_sp,
            y=y_sp,
            t=t_sp,
            dt=payload.get("dt"),
            train_ratio=ratio_val,
            n_train=int(n_tr_raw) if n_tr_raw is not None else None,
            n_val=int(n_va_raw) if n_va_raw is not None else None,
            detrend_mode=detrend_mode,
            normalize=norm_raw,
            allow_irregular_sampling=bool(payload.get("allow_irregular_sampling", False)),
            raise_on_error=False,
        )
        if res.status != "failure" and res.data is not None:
            enriched_sp = dict(res.data)
            enriched_sp["split_info"] = res.data["split_metadata"]
            enriched_sp["fit_stats"] = res.data["preprocessing_info"]
            if store is not None:
                for key_ds, key_ref in (
                    ("train_dataset", "train_dataset_ref"),
                    ("val_dataset", "val_dataset_ref"),
                ):
                    if isinstance(enriched_sp.get(key_ds), Mapping):
                        obj_ds = restore_model(enriched_sp[key_ds])
                        _store_put_object(store, req["project_id"], obj_ds)
                        enriched_sp[key_ref] = {"id": obj_ds.id, "revision": obj_ds.revision}
            res = replace(res, data=enriched_sp)
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.select_model_order":
        ds_sel = _resolve_from_store_or_inline(
            payload,
            inline_keys=("train_dataset", "dataset"),
            ref_keys=("train_dataset_ref", "dataset_ref"),
            store=store,
            project_id=req["project_id"],
        )
        val_ds_sel = _resolve_from_store_or_inline(
            payload,
            inline_keys=("val_dataset",),
            ref_keys=("val_dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        allow_irreg_sel = bool(payload.get("allow_irregular_sampling", False))
        if ds_sel is None:
            u_sel = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
            y_sel = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
            t_sel = (
                _coerce_array(payload["t"], name="t", ndim=1)
                if payload.get("t") is not None
                else None
            )
            ds_sel = resolve_dataset_inputs(
                dataset=None,
                u=u_sel,
                y=y_sel,
                t=t_sel,
                dt=payload.get("dt"),
                require_uniform=not allow_irreg_sel,
                allow_irregular_sampling=allow_irreg_sel,
            )
        if val_ds_sel is None and payload.get("train_ratio") is not None:
            tr_ratio = _opt_finite_float(payload, options, ("train_ratio",), default=None)
            assert tr_ratio is not None
            ds_sel, val_ds_sel = split_dataset(
                dataset=ds_sel,
                train_ratio=tr_ratio,
                allow_irregular_sampling=allow_irreg_sel,
            )

        family_val = str(_pick_param(payload, options, "family", "arx"))
        criterion_val = str(_pick_param(payload, options, "criterion", "bic"))
        sub_method = str(_pick_param(payload, options, "subspace_method", "moesp"))
        horizon_raw = payload.get("horizon")
        if horizon_raw is not None and (not _is_non_bool_int(horizon_raw) or int(horizon_raw) < 2):
            raise ValidationError(f"horizon deve ser inteiro >= 2, recebido {horizon_raw!r}.")
        seed_sel = payload.get("seed")
        if seed_sel is not None and not _is_non_bool_int(seed_sel):
            raise ValidationError(f"seed deve ser inteiro ou null, recebido {seed_sel!r}.")

        cand_raw = payload.get("candidates")
        orders_raw = payload.get("orders")
        cand_map: Mapping[str, Any] = cand_raw if isinstance(cand_raw, Mapping) else {}
        default_orders: tuple[int, ...] | None = None
        if orders_raw is not None:
            default_orders = _parse_int_range(orders_raw, name="orders", min_val=1)
        elif cand_raw is not None and not isinstance(cand_raw, Mapping):
            default_orders = _parse_int_range(cand_raw, name="candidates", min_val=1)

        na_raw = payload.get("na_range", cand_map.get("na_range"))
        nb_raw = payload.get("nb_range", cand_map.get("nb_range"))
        nf_raw = payload.get("nf_range", cand_map.get("nf_range"))
        nk_raw = payload.get("nk_range", cand_map.get("nk_range"))
        ord_raw = payload.get("order_range", cand_map.get("order_range"))

        na_range = (
            _parse_int_range(na_raw, name="na_range", min_val=1)
            if na_raw is not None
            else (default_orders or (1, 2, 3, 4))
        )
        nb_range = (
            _parse_int_range(nb_raw, name="nb_range", min_val=1)
            if nb_raw is not None
            else (default_orders or (1, 2, 3, 4))
        )
        nf_range = (
            _parse_int_range(nf_raw, name="nf_range", min_val=1)
            if nf_raw is not None
            else (default_orders or (1, 2, 3, 4))
        )
        nk_range = (
            _parse_int_range(nk_raw, name="nk_range", min_val=0) if nk_raw is not None else (1,)
        )
        order_range = (
            _parse_int_range(ord_raw, name="order_range", min_val=1)
            if ord_raw is not None
            else (default_orders or (1, 2, 3, 4))
        )

        res = select_model_order(
            ds_sel,
            val_ds_sel,
            family=family_val,
            criterion=criterion_val,
            na_range=na_range,
            nb_range=nb_range,
            nf_range=nf_range,
            nk_range=nk_range,
            order_range=order_range,
            horizon=int(horizon_raw) if horizon_raw is not None else None,
            subspace_method=sub_method,
            allow_irregular_sampling=allow_irreg_sel,
            seed=int(seed_sel) if seed_sel is not None else None,
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.validate_model":
        model = _resolve_from_store_or_inline(
            payload,
            inline_keys=("model", "plant"),
            ref_keys=("model_ref", "plant_ref"),
            store=store,
            project_id=req["project_id"],
        )
        val_ds = _resolve_from_store_or_inline(
            payload,
            inline_keys=("val_dataset", "dataset"),
            ref_keys=("val_dataset_ref", "dataset_ref"),
            store=store,
            project_id=req["project_id"],
        )
        if model is None or val_ds is None:
            raise ValidationError("validate_model exige 'model' e 'val_dataset'.")
        train_ds = _resolve_from_store_or_inline(
            payload,
            inline_keys=("train_dataset",),
            ref_keys=("train_dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        res = validate_model(model, val_ds, train_dataset=train_ds, raise_on_error=False)
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    ds = _resolve_from_store_or_inline(
        payload,
        inline_keys=("dataset",),
        ref_keys=("dataset_ref",),
        store=store,
        project_id=req["project_id"],
    )
    val_ds = _resolve_from_store_or_inline(
        payload,
        inline_keys=("val_dataset",),
        ref_keys=("val_dataset_ref",),
        store=store,
        project_id=req["project_id"],
    )
    u_arr = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
    y_arr = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
    t_arr = _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
    dt_val = payload.get("dt")
    allow_irreg = bool(payload.get("allow_irregular_sampling", False))
    seed = payload.get("seed")

    if op == "identification.fit_arx":
        res = fit_arx(
            dataset=ds,
            val_dataset=val_ds,
            u=u_arr,
            y=y_arr,
            t=t_arr,
            dt=dt_val,
            na=int(payload.get("na", 2)),
            nb=payload.get("nb", 2),
            nk=payload.get("nk", 1),
            detrend=str(payload.get("detrend", "none")),
            allow_irregular_sampling=allow_irreg,
            seed=seed,
            raise_on_error=False,
        )
    elif op == "identification.fit_oe":
        res = fit_oe(
            dataset=ds,
            val_dataset=val_ds,
            u=u_arr,
            y=y_arr,
            t=t_arr,
            dt=dt_val,
            nb=payload.get("nb", 2),
            nf=int(payload.get("nf", 2)),
            nk=payload.get("nk", 1),
            allow_irregular_sampling=allow_irreg,
            seed=seed,
            raise_on_error=False,
        )
    else:  # fit_subspace
        res = fit_subspace(
            dataset=ds,
            val_dataset=val_ds,
            u=u_arr,
            y=y_arr,
            t=t_arr,
            dt=dt_val,
            order=payload.get("order"),
            horizon=payload.get("horizon"),
            method=str(_pick_param(payload, options, "method", "moesp")),
            estimate_feedthrough=bool(payload.get("estimate_feedthrough", False)),
            allow_irregular_sampling=allow_irreg,
            seed=seed,
            raise_on_error=False,
        )

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )
