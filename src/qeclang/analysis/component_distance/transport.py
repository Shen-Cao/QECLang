"""Analyze a normalized child or reuse its evidence on another verified parent."""
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.constructions.cyclic_components import (
    UnsupportedComponents, admit_cyclic_components, factor_cyclic_components,
)
from .child import choose_backend, inspect_child, produce
from .model import SCHEMA, ComponentDistanceLimits, bind_claim, bind_factor, report


def admit_factor(lift, certificate, limits, usage):
    work = ArithmeticBudget(limits.factor.max_steps)
    try:
        return admit_cyclic_components(lift, certificate, limits=limits.factor, budget=work)
    finally:
        usage["factor_verification_steps"] = work.used


def _analyze(lift, certificate, backend, archived, generate, limits):
    out = report(SCHEMA, limits)
    used = out["usage"]
    try:
        if certificate is None and generate:
            factored = factor_cyclic_components(lift, limits=limits.factor)
            used["factor_production_steps"] = factored["steps"]
            if factored["status"] != "factored":
                return {**out, "status": factored["status"], "reason": factored["reason"]}
            certificate = factored["certificate"]
        relation = admit_factor(lift, certificate, limits, used)
        bind_factor(out, relation)
        if generate:
            name = choose_backend(relation, backend)
            out["backend"] = name
            archived = produce(relation, name, limits, used)
        else:
            if type(archived) is not dict:
                raise ValueError("expected archived child evidence")
            name = archived.get("backend")
            required = name if backend == "auto" else choose_backend(relation, backend)
            if name not in ("analytic", "binomial", "orbit") or required != name:
                raise ValueError("requested backend differs from archived evidence")
            out["backend"] = name
        try:
            child = inspect_child(relation, archived, limits, used["verification"])
        except UnsupportedComponents as exc:
            # A declared scientific proof must actually apply to the normalized child.
            raise ValueError("archived evidence does not apply to this child") from exc
        bind_claim(out, relation, child.claim)
        out["child_evidence"] = child.evidence
        if child.interrupted and out["status"] == "bounded":
            out["reason"] = child.interrupted
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except UnsupportedComponents as exc:
        out.update(status="unsupported", reason=str(exc))
    except (ValueError, TypeError, KeyError) as exc:
        out.update(status="invalid_record", reason=str(exc))
    return out


def certify_component_distance(lift, *, factor_certificate=None, backend="auto", limits=ComponentDistanceLimits()):
    """Analyze only the normalized child and verify its evidence before transport.

    Parent relation production and inspection, child chart, child solver and
    independent child verification are separate budgeted stages. In orbit
    mode a verified chart alone gives ranks and the attainable Q=1 upper
    witness whenever the child has logical qubits.
    """
    return _analyze(lift, factor_certificate, backend, None, True, limits)


def transport_component_distance(lift, factor_certificate, child_evidence, *, backend="auto",
                                 limits=ComponentDistanceLimits()):
    """Recheck existing evidence against the normalized child without invoking any solver."""
    return _analyze(lift, factor_certificate, backend, child_evidence, False, limits)
