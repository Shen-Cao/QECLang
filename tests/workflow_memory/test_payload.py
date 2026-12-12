"""Data-only syntax, nominal widths and canonical memory artifacts."""
from copy import deepcopy
from hashlib import sha256

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode
from qeclang.experiments.memory_pair import api, run_memory_pair
from qeclang.io import to_dict
from qeclang.workflow import Program
from qeclang.workflow.artifacts import ARTIFACT_SCHEMA, describe
from qeclang.workflow.import_artifact import (
    ArtifactImportError, ImportBudget, ImportLimitExceeded, ImportLimits, import_artifact,
)
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json


LEFT = CSSCode(BinaryMatrix((), 4), BinaryMatrix((13, 14), 4))
RIGHT = CSSCode(BinaryMatrix((3, 5, 9, 9), 4), BinaryMatrix((0,), 4))
REQUEST = dict(schema="qeclang.memory_pair.v1", probability_ppm=420000, confidence_ppm=950000,
               trials=32, seed=7, iterations=0, osd_bits=80, source=None, target=dict(max_weight=2, max_nodes=24))


def _document(receipt=None):
    nodes = [dict(id=label, op="css.literal", inputs=[], params=dict(code=to_dict(code)))
             for label, code in (("left", LEFT), ("right", RIGHT))]
    params = {"request": deepcopy(REQUEST)}
    if receipt is not None:
        params["receipt"] = receipt
    nodes.append(dict(id="measure", op="css.memory_pair" if receipt is None else "css.import_memory_pair",
                      inputs=["left", "right"], params=params))
    return dict(schema="qeclang.program.v1", nodes=nodes, outputs=["measure"])


def _sign(record):
    payload = {k: v for k, v in record.items() if k != "receipt_id"}
    digest = sha256(b"qeclang.memory_pair_receipt.v1\x00" + canonical_json(payload).encode()).hexdigest()
    return {**payload, "receipt_id": digest}


def _artifact(payload):
    body = dict(kind="memory_pair", payload=payload)
    encoded = canonical_json(dict(schema=ARTIFACT_SCHEMA, **body))
    return dict(**body, digest=sha256(encoded.encode()).hexdigest())


@pytest.fixture(scope="module")
def sample():
    record = run_memory_pair(LEFT, RIGHT, REQUEST)
    assert record["first_discordance"] is not None
    return record


def test_syntax_and_artifacts_do_not_run_or_authenticate_a_measurement(sample, monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("memory syntax admission ran an experiment")

    monkeypatch.setattr(api, "observe", forbid)
    monkeypatch.setattr(api, "replay_trials", forbid)
    for record in (None, sample, _sign(dict(sample, trace_sha256="0" * 64))):
        plan = Program.from_dict(_document(record))
        pair = plan.nodes[-1]
        assert pair.inputs == ("left", "right") and pair.result_type == "memory_pair"
        assert pair.code_id is pair.sector is None and pair.n == 4
        if record is not None:
            artifact = describe("memory_pair", record)
            assert artifact == _artifact(record)
            decoded = import_artifact(artifact, "memory_pair")
            assert decoded == record
            decoded["request"]["target"].clear()
            assert artifact["payload"] == record and pair.params["receipt"] == record


@pytest.mark.parametrize("change", [
    lambda r: r.update(extra=0), lambda r: r.pop("target"), lambda r: r.update(seed=True),
    lambda r: r.update(probability_ppm=1000001), lambda r: r.update(confidence_ppm=0),
    lambda r: r.update(trials=0), lambda r: r.update(iterations=0.0),
    lambda r: r["target"].update(max_nodes=False), lambda r: r["target"].update(max_weight=5),
])
def test_request_shape_and_weight_limits(change):
    data = _document()
    change(data["nodes"][-1]["params"]["request"])
    with pytest.raises(ValueError):
        Program.from_dict(data)


def test_input_types_nominal_widths_and_ordered_request_match(sample):
    for record in (None, sample):
        data = _document(record)
        data["nodes"][1]["params"]["code"]["n"] = 5
        with pytest.raises(ValueError, match="equal physical widths"):
            Program.from_dict(data)
        data = _document(record)
        data["nodes"][-1]["params"]["origin"] = None
        with pytest.raises(ValueError):
            Program.from_dict(data)
        data = _document(record)
        data["nodes"][1] = dict(id="right", op="css.sparse", inputs=["left"], params={})
        with pytest.raises(ValueError, match="input types"):
            Program.from_dict(data)
    data = _document(sample)
    data["nodes"][-1]["params"]["request"]["seed"] += 1
    with pytest.raises(ValueError, match="request"):
        Program.from_dict(data)
    altered = deepcopy(sample)
    altered["first_discordance"]["source"]["syndrome"]["sx"] = "0x1"
    with pytest.raises(ValueError, match="width"):
        Program.from_dict(_document(_sign(altered)))


@pytest.mark.parametrize("change", [
    lambda r: r.update(n=4.0), lambda r: r.update(source_k=False), lambda r: r.update(target_k=5),
    lambda r: r.update(source="F" * 64), lambda r: r.update(stream_sha256="abc"),
    lambda r: r.update(stream_format="other"), lambda r: r.update(extra=True),
    lambda r: r["costs"].update(osd_work=-1), lambda r: r["costs"].update(branch_bits=True),
    lambda r: r["costs"].pop("site_draws"), lambda r: r["outcomes"]["success"].update(success=7.0),
    lambda r: r["outcomes"]["logical_failure"].update(success=33),
    lambda r: r["sectors"]["source"]["x"].update(nodes=False),
    lambda r: r["sectors"]["source"]["z"].pop("found"),
    lambda r: r["sectors"]["target"]["z"].update(peak_nodes=25),
    lambda r: r.update(first_discordance=None),
    lambda r: r["first_discordance"].update(trial_index=True),
    lambda r: r["first_discordance"]["error"].update(x="0x10"),
    lambda r: r["first_discordance"]["source"]["residual"].update(z="0x00"),
    lambda r: r["first_discordance"]["target"]["validated_correction"].update(x=False),
    lambda r: r["first_discordance"]["target"].update(outcome="decoder_failure"),
])
def test_resigned_malformed_receipts_are_not_legal_artifacts(sample, change):
    damaged = deepcopy(sample)
    change(damaged)
    forged = _sign(damaged)
    with pytest.raises(ValueError):
        describe("memory_pair", forged)
    with pytest.raises(ValueError):
        Program.from_dict(_document(forged))
    with pytest.raises(ArtifactImportError):
        import_artifact(_artifact(forged), "memory_pair")


def test_digest_and_resource_boundaries(sample):
    changed = dict(sample, receipt_id="0" * 64)
    with pytest.raises(ArtifactImportError, match="digest"):
        import_artifact(_artifact(changed), "memory_pair")
    artifact = _artifact(sample)
    budget = ImportBudget(max_artifact_bytes=len(canonical_json(artifact)))
    assert import_artifact(artifact, "memory_pair", budget=budget) == sample
    with pytest.raises(ImportLimitExceeded):
        import_artifact(artifact, "memory_pair", budget=budget)
    with pytest.raises(JSONLimitExceeded):
        describe("memory_pair", sample, limits=JSONLimits(max_bytes=100))
    with pytest.raises(ImportLimitExceeded, match="max_axis"):
        import_artifact(artifact, "memory_pair", limits=ImportLimits(max_axis=3))
    altered = deepcopy(sample)
    altered["first_discordance"]["target"]["syndrome"]["sx"] = "0x10"
    with pytest.raises(ImportLimitExceeded, match="max_axis"):
        import_artifact(_artifact(_sign(altered)), "memory_pair", limits=ImportLimits(max_axis=4))


def test_large_declarations_do_not_allocate_work_or_masks(sample):
    data = _document()
    data["nodes"][-1]["params"]["request"]["trials"] = 2**53 - 1
    assert Program.from_dict(data).nodes[-1].params["request"]["trials"] == 2**53 - 1
    huge = _sign(dict(sample, n=2**200))
    artifact = describe("memory_pair", huge)
    with pytest.raises(ImportLimitExceeded, match="max_axis"):
        import_artifact(artifact, "memory_pair")
