"""Stim execution and forward single-fault injection. No noisy trial estimates."""

from dataclasses import asdict
from itertools import product
import json

from qeclang.algebra.binary import set_bits
from qeclang.analysis.frame_io import export_logical_frame
from qeclang.analysis.logicals import css_logicals
from qeclang.circuits import CircuitNoise, css_memory
from qeclang.circuits.stim_backend import compile_detector_model, compile_stim
from qeclang.constructions.records import from_dict
from qeclang.io import to_dict
from qeclang.workflow.json_input import canonical_json, measure_json_data
from rate_optimum import e2_reader, e2_record

from .packet import (
    BUDGET,
    LIMITS,
    MANIFESTS,
    SCHEMA,
    STIM,
    STRICT,
    ConversionFailure,
    StimVersionMismatch,
    digest,
    equal,
    manifest,
    request,
    require,
    small,
)


def _input(case):
    if case in MANIFESTS:
        raw = manifest(case)
        packet = e2_record.produce(raw, witness_only=True)
        e2_reader.inspect(raw, packet, max_halves=0)
        source = json.loads(packet)
        body = source["body"]
        code = from_dict(body["manifest"]).lower(max_bits=19845, max_blocks=4, max_sites=126)
        frame = body["frame"]
        for s, matrix in (("x", code.hx), ("z", code.hz)):
            equal([list(set_bits(w)) for w in matrix.rows], body["checks"][s], "E2 row binding")
    else:
        code = small(case)
        frame = export_logical_frame(code, **e2_record.FRAME_LIMITS)
        source = dict(code=to_dict(code), frame=frame)
    logicals = css_logicals(code)
    for s in ("x", "z"):
        equal(
            [list(set_bits(w)) for w in getattr(logicals, s)],
            frame[s + "_logicals"],
            "builder logical frame differs from source",
        )
    return source, code


def _ir_data(ir):
    result = dict(
        schema="qeclang.circuit.v1",
        n_data=ir.n_data,
        n_qubits=ir.n_qubits,
        preparation=[(g.x, g.z, g.phase) for g in ir.preparation.generators],
        metadata=asdict(ir.metadata),
        operations=[asdict(op) for op in ir.operations],
        detectors=ir.detectors,
        observables=ir.observables,
    )
    require(digest(result) == ir.fingerprint(), "IR fingerprint disagreement")
    return json.loads(canonical_json(result))


def _responses(stim, np, native, ir, compiled, model):
    """One noiseless FlipSimulator lane per physical nonidentity Pauli branch."""
    lanes = compiled.fault_terms_bound
    sim = stim.FlipSimulator(
        batch_size=lanes, num_qubits=ir.n_qubits, disable_stabilizer_randomization=True
    )
    sites = []
    lane = 0
    for i, op in enumerate(ir.operations):
        if op.probability is None:
            sim.do(stim.CircuitInstruction(op.name, op.targets))
            continue
        start = lane
        if op.name.startswith("DEPOLARIZE"):
            strings = product("IXYZ", repeat=len(op.targets))
        else:
            strings = [(op.name[0],)]
        for paulis in strings:
            if all(p == "I" for p in paulis):
                continue
            for qubit, p in zip(op.targets, paulis, strict=True):
                if p != "I":
                    sim.set_pauli_flip(p, qubit_index=qubit, instance_index=lane)
            lane += 1
        sites.append((i, start, lane))
    require(lane == lanes, "incomplete fault injection")
    sim.do(native[-(compiled.detectors + compiled.observables) :])
    flips = np.vstack((sim.get_detector_flips(), sim.get_observable_flips()))
    packed = np.packbits(flips.T, axis=1, bitorder="little")
    columns = [0] * model.num_faults
    for i, row in enumerate((*model.checks.rows, *model.observables.rows)):
        for j in row:
            columns[j] |= 1 << i
    index = {mask: j for j, mask in enumerate(columns)}
    require(len(index) == len(columns) and 0 not in index, "ambiguous DEM response")
    index[0] = -1
    ids = [index.get(int.from_bytes(row, "little")) for row in packed]
    require(None not in ids, "physical response absent from DEM")
    return [[i, ids[start:stop]] for i, start, stop in sites]


def _model(stim, np, native, ir, compiled, work):
    try:
        artifact = compile_detector_model(compiled)
    except ValueError as exc:
        reason = "native detector analysis exceeds max_detector_model_work"
        if work <= BUDGET or str(exc) != reason:
            raise
        return dict(status="budget_exhausted", reason=reason)
    require(work <= BUDGET, "unexpected DEM beyond budget")
    model = artifact.model
    require(
        (model.num_detectors, model.num_observables) == (compiled.detectors, compiled.observables),
        "unexpected model dimensions",
    )
    return dict(
        status="compiled",
        text=artifact.text,
        model_sha256=model.fingerprint(),
        events=_responses(stim, np, native, ir, compiled, model),
    )


def _reference(np, native, ir):
    """Probe the native measurement-to-events conversion at its reference and every unit offset."""
    raw = native.reference_sample()
    probes = np.eye(len(raw) + 1, len(raw), k=-1, dtype=bool)
    probes ^= raw
    offsets = native.compile_m2d_converter().convert(measurements=probes, append_observables=True)
    bits = raw.astype(int).tolist()
    parities = [sum(bits[i] for i in row) % 2 for row in ir.detectors + ir.observables]
    require(not offsets[0].any() and not any(parities), "inconsistent known-state reference")
    return dict(
        measurements=bits,
        parities=parities,
        flips=offsets[0].astype(int).tolist(),
        columns=[np.flatnonzero(row).tolist() for row in offsets[1:]],
    )


def _load_backend():
    """Load both optional packages before entering the conversion error boundary."""
    try:
        import stim

        if stim.__version__ != STIM:
            raise StimVersionMismatch("requires Stim 1.16.0")
        import numpy as np

        # Stim can load NumPy compatibility modules on its first array return.
        sample = stim.Circuit("M 0").reference_sample()
        if not isinstance(sample, np.ndarray) or sample.dtype != bool or sample.tolist() != [False]:
            raise ImportError("unexpected Stim reference array")
        bits = np.vstack((sample, np.eye(1, dtype=bool)))
        packed = np.packbits(bits.T, axis=1, bitorder="little")
        if np.flatnonzero(bits).tolist() != [1] or packed.tolist() != [[2]]:
            raise ImportError("unexpected NumPy bit layout")
    except (ImportError, StimVersionMismatch):
        raise
    except Exception as exc:
        raise ImportError("cannot load Stim or NumPy") from exc
    return stim, np


def produce(case, basis, rounds, *, no_storage=False):
    spec = request(case, basis, rounds, no_storage)
    source, code = _input(case)
    noise = CircuitNoise(**spec["noise"])
    ir = css_memory(code, basis=basis, rounds=rounds, noise=noise)
    stim, np = _load_backend()
    try:
        return _compile(stim, np, spec, source, ir)
    except (ValueError, ArithmeticError, OSError, RuntimeError, TypeError) as exc:
        raise ConversionFailure("memory conversion failed") from exc


def _compile(stim, np, spec, source, ir):
    compiled = compile_stim(ir)
    native = compiled.to_stim()
    reference = _reference(np, native, ir)
    ideal = native.without_noise().compile_detector_sampler(seed=17)
    shots = ideal.sample(32, append_observables=True)
    require(not shots.any(), "ideal boundary flip")
    work = compiled.fault_terms_bound * (compiled.detectors + compiled.observables)
    model = _model(stim, np, native, ir, compiled, work)
    body = dict(
        request=spec,
        source=source,
        ir=_ir_data(ir),
        stim=compiled.text,
        summary=compiled.summary(),
        strict=STRICT,
        dem_work=work,
        model=model,
        reference=reference,
        ideal=dict(seed=17, flips=["".join(map(str, row)) for row in shots.astype(int)]),
    )
    record = dict(schema=SCHEMA, body=body)
    record["sha256"] = digest(record)
    measure_json_data(record, limits=LIMITS)
    return canonical_json(record).encode("ascii")
