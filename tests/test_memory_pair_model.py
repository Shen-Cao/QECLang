from dataclasses import asdict, replace
from pathlib import Path
import subprocess
import sys

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode, SparseCSSCode
from qeclang.decoding.branch import BranchDecoder
from qeclang.decoding.matched import MatchedDecodingLimits, MatchedDecodingLimitExceeded
from qeclang.experiments.memory_pair.model import (
    REQUEST_SCHEMA, MemoryPairLimitExceeded, MemoryPairLimits, admit, costs,
)


SOURCE = CSSCode(BinaryMatrix((3,), 4), BinaryMatrix((3, 12), 4))
TARGET = CSSCode(BinaryMatrix((3, 12, 15), 4), BinaryMatrix((15,), 4))
REQUEST = dict(schema=REQUEST_SCHEMA, probability_ppm=31_250, confidence_ppm=950_000,
               seed=0, iterations=2, osd_bits=7, trials=3,
               source={"max_weight": 1, "max_nodes": 2}, target={"max_weight": 2, "max_nodes": 5})
TIGHT = MemoryPairLimits(max_qubits=4, max_checks=3, max_edges=8, max_frame_bits=48, max_validation_work=24,
                         max_trials=3, max_iterations=2, max_site_draws=12, max_osd_bits=7,
                         max_branch_bits=93, max_total_nodes=42, max_bp_work=369, max_osd_work=72)


def test_unequal_presentations_use_shared_work_and_per_arm_peaks():
    parsed = admit(SOURCE, TARGET, REQUEST, TIGHT)
    usage = costs(SOURCE, TARGET, parsed)
    assert usage == dict(site_draws=12, frame_bits=48, validation_work=24, branch_bits=93,
                         total_nodes=42, bp_work=369, osd_work=72)
    assert usage["validation_work"] == max(SparseCSSCode.from_packed(c).validation_work for c in (SOURCE, TARGET))
    assert usage["branch_bits"] == max(
        BranchDecoder(matrix, **parsed[key]).payload_bits
        for key, code in (("source", SOURCE), ("target", TARGET)) for matrix in (code.hx, code.hz))
    assert type(TIGHT.matched()) is MatchedDecodingLimits
    assert all(getattr(TIGHT, name) == value for name, value in asdict(TIGHT.matched()).items())
    assert issubclass(MemoryPairLimitExceeded, MatchedDecodingLimitExceeded)
    for key, limit in asdict(TIGHT).items():
        with pytest.raises(MemoryPairLimitExceeded):
            admit(SOURCE, TARGET, REQUEST, replace(TIGHT, **{key: 0 if key == "max_receipt_bytes" else limit-1}))


def test_disabled_search_and_full_vs_capped_osd_payload():
    data = {**REQUEST, "osd_bits": 1024, "source": None, "target": None}
    limits = MemoryPairLimits(max_total_nodes=0, max_branch_bits=0)
    out = costs(SOURCE, TARGET, admit(SOURCE, TARGET, data, limits))
    assert out["total_nodes"] == out["branch_bits"] == 0
    assert out["osd_work"] == 3*(1+2+3+1)*(4+1)
    one_arm = {**REQUEST, "target": None}
    assert costs(SOURCE, TARGET, admit(SOURCE, TARGET, one_arm, TIGHT))["total_nodes"] == 3*2*2


def test_request_detaches_shared_nested_objects_and_preserves_endpoints():
    branch = {"max_nodes": 0, "max_weight": 4}
    request = {**REQUEST, "source": branch, "target": branch, "seed": 2**63-1, "iterations": 0, "osd_bits": 0}
    for p, confidence in ((0, 1), (1_000_000, 999_999)):
        request.update(probability_ppm=p, confidence_ppm=confidence)
        out = admit(SOURCE, TARGET, request, MemoryPairLimits())
        assert type(out) is dict and out == request and out is not request
        out["source"]["max_weight"] = 1
        assert branch["max_weight"] == out["target"]["max_weight"] == 4


def test_empty_width_zero_logicals_and_zero_check_presentations():
    for code in (CSSCode(BinaryMatrix.zeros(2, 0), BinaryMatrix.zeros(1, 0)),
                 CSSCode(BinaryMatrix.identity(4), BinaryMatrix.zeros(0, 4)),
                 CSSCode(BinaryMatrix.zeros(0, 4), BinaryMatrix.zeros(0, 4))):
        data = {**REQUEST, "source": None, "target": {"max_weight": 0, "max_nodes": 0}}
        assert admit(code, code, data, MemoryPairLimits()) == data


@pytest.mark.parametrize("field,invalid", [
    ("probability_ppm", -1), ("probability_ppm", 1_000_001), ("confidence_ppm", 0),
    ("confidence_ppm", 1_000_000), ("trials", 0), ("trials", 2**53), ("seed", -1), ("seed", 2**63),
    ("osd_bits", -1), ("iterations", -1), ("schema", "qeclang.memory_pair.v2"),
    ("source", []), ("target", {}), ("target", {"max_weight": 5, "max_nodes": 3}),
    ("source", {"max_weight": 1, "max_nodes": 2, "extra": 1}),
])
def test_strict_request_fields(field, invalid):
    with pytest.raises(ValueError):
        admit(SOURCE, TARGET, {**REQUEST, field: invalid}, MemoryPairLimits())


def test_plain_integers_and_exact_envelopes():
    for field in REQUEST:
        missing = {k: v for k, v in REQUEST.items() if k != field}
        with pytest.raises(ValueError):
            admit(SOURCE, TARGET, missing, TIGHT)
        for value in (True, 1.0):
            with pytest.raises(ValueError):
                admit(SOURCE, TARGET, {**REQUEST, field: value}, TIGHT)
    for field in ("max_nodes", "max_weight"):
        for value in (True, 1.0, -1):
            invalid = {**REQUEST["source"], field: value}
            with pytest.raises(ValueError):
                admit(SOURCE, TARGET, {**REQUEST, "source": invalid}, TIGHT)
    with pytest.raises(ValueError):
        admit(SOURCE, TARGET, {**REQUEST, "unknown": None}, TIGHT)
    with pytest.raises(MemoryPairLimitExceeded):
        admit(SOURCE, TARGET, {**REQUEST, "source": [0]*100}, TIGHT)
    with pytest.raises(ValueError):
        admit(SOURCE, CSSCode(BinaryMatrix.zeros(0, 5), BinaryMatrix.zeros(0, 5)), REQUEST, TIGHT)
    with pytest.raises(TypeError):
        admit(SparseCSSCode.from_packed(SOURCE), TARGET, REQUEST, TIGHT)
    with pytest.raises(TypeError):
        admit(SOURCE, TARGET, REQUEST, TIGHT.matched())


@pytest.mark.parametrize("first,second", [("workflow", "experiments.memory_pair"),
                                          ("experiments.memory_pair", "workflow")])
def test_import_in_either_order(first, second):
    src = Path(__file__).parents[1].resolve() / "src"
    code = f"import sys; sys.path.insert(0,sys.argv[1]); import qeclang.{first}; import qeclang.{second}"
    subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code, str(src)], check=True, timeout=15)
