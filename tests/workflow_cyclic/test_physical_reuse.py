"""Only direct, independently verified child premises can be rebound to a parent."""
import pytest

from qeclang.analysis import syndrome_branch
from qeclang.analysis.certificate_io import certificate_record
from qeclang.analysis.certificates import certify_css_logical
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.archive import ArchiveLimits, ArchiveRefused, InMemoryEvidenceStore, publish
from qeclang.archive.cyclic_reuse import make_cyclic_reuse_program
from qeclang.constructions.cyclic_components import factor_cyclic_components
from qeclang.constructions.records import fingerprint
from qeclang.experiments.study import _candidate
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run, operations
from qeclang.workflow.cyclic.builder import cyclic_program


@pytest.fixture(scope="module")
def archive():
    child = _candidate([0, 1], [0, 5], 13)
    code = child.lower()
    data = cyclic_program(child, certify_cyclic_quotient(child)["certificate"])

    def emit(name, op, *inputs, **params):
        data["nodes"].append(dict(id=name, op=op, inputs=list(inputs), params=params))

    def bridge(name, proof, *, prior="baseline"):
        emit(name, "lift.cyclic_from_css", "source", prior, "code", proof)

    emit("code", "lift.css", "source")
    exclusions = {}
    for sector, sites in (("x", (0, 3, 8, 24, 25)), ("z", (0, 1, 2, 15, 20))):
        proof = syndrome_branch.certify_syndrome_branch(code, sector, 4)
        assert proof["status"] == "excluded" and proof["memberships"]
        exclusions[sector] = proof
        logical = certify_css_logical(code, sector, sum(1 << i for i in sites))
        emit(sector + "_low", "css.import_exclusion", "code", record=proof)
        emit(sector + "_high", "css.import_witness", "code", certificate=certificate_record(code, logical))
        emit(sector, "css.combine_distance", "code", sector + "_low", sector + "_high")
    emit("low", "lift.cyclic_exclusion", "source", "baseline", "code", "z_low")
    emit("upper", "css.witness_distance", "code", "x_high")
    bridge("high", "upper")
    bridge("combined", "upper", prior="low")
    emit("both", "css.full_distance", "code", "x", "z")
    bridge("full", "both")

    # Even when their output digests coincide with other checked artifacts,
    # the following paths have different execution and dependency contracts.
    emit("search", "css.distance", "code", sector="x", max_weight=1, max_candidates=30)
    emit("found", "css.witness", "code", "search")
    emit("found_bound", "css.witness_distance", "code", "found")
    bridge("from_search", "found_bound")
    emit("branch", "css.exclude_sparse", "code", sector="x", through=4, max_steps=10000)
    emit("branch_claim", "css.combine_distance", "code", "branch", "x_high")
    bridge("from_generated", "branch_claim")
    emit("moved", "css.transport_distance", "code", "code", "x",
         relation="permutation", permutation=list(range(code.n)))
    bridge("from_transport", "moved")
    emit("again", "lift.css", "source")
    emit("alias_low", "css.import_exclusion", "again", record=exclusions["z"])
    emit("second_copy", "lift.cyclic_exclusion", "source", "high", "again", "alias_low")
    data["outputs"] = ["full"]
    program = Program.from_dict(data)
    run = execute(program)
    assert run["status"] == "completed", run["trace"][-1]
    store = InMemoryEvidenceStore()
    key = publish(program, run, store)["bundle_id"]
    parent = _candidate([1, 6], [2, 27], 65)
    return store, key, parent, factor_cyclic_components(parent)["certificate"]


@pytest.mark.parametrize("name,interval,branches,witnesses", [
    ("low", (5, 17), 1, 0),
    ("high", (1, 5), 0, 1),
    ("combined", (5, 5), 1, 1),
    ("full", (5, 5), 2, 2),
])
def test_rebind_only_selected_local_evidence(archive, monkeypatch, name, interval, branches, witnesses):
    store, key, parent, factor = archive

    def forbid(*args, **kwargs):
        pytest.fail("archive reuse must not run a producer")

    monkeypatch.setattr(operations, "css_distance", forbid)
    monkeypatch.setattr(operations, "certify_css_logical", forbid)
    monkeypatch.setattr(syndrome_branch, "certify_syndrome_branch", forbid)
    program = make_cyclic_reuse_program(store, key, name, parent, factor)
    ops = [node.op for node in program.nodes]
    assert ops.count("lift.css") == 1 and ops.count("css.import_exclusion") == branches
    assert ops.count("css.import_witness") == witnesses
    assert not {"css.transport_distance", "css.distance", "css.exclude_sparse", "css.witness"} & set(ops)
    limits = ExecutionLimits(max_axis=26, max_matrix_bits=845, max_basis_bits=0,
                             max_candidates=0, max_exclusion_steps=0)
    result = execute(program, limits=limits, verify_relations=False)
    assert result["status"] == "completed", result["trace"][-1]
    assert result["ledger"]["peak_requested"]["axis"] == 26
    inspection = inspect_run(program, result)
    assert inspection["status"] == "checked", inspection["reason"]
    claim = inspection["claims"][-1]
    assert claim["source"] == fingerprint(parent) and (claim["n"], claim["k"]) == (130, 10)
    assert (claim["lower_bound"], claim["upper_bound"]) == interval
    assert claim["distance"] == (5 if interval == (5, 5) else None)


@pytest.mark.parametrize("name", ["from_search", "from_generated", "from_transport", "second_copy"])
def test_reject_search_transport_and_distinct_nominal_expansions(archive, name):
    store, key, parent, factor = archive
    with pytest.raises(ValueError, match="direct child evidence|single direct CSS"):
        make_cyclic_reuse_program(store, key, name, parent, factor)


def test_child_verification_requires_resources_on_read_and_execution(archive):
    store, key, parent, factor = archive
    strict = ArchiveLimits(inspection=InspectionLimits(max_exclusion_verify_steps=0))
    with pytest.raises(ArchiveRefused) as error:
        make_cyclic_reuse_program(store, key, "full", parent, factor, limits=strict)
    assert error.value.inspection["status"] == "budget_exhausted"
    program = make_cyclic_reuse_program(store, key, "full", parent, factor)
    result = execute(program, limits=ExecutionLimits(max_matrix_bits=844))
    assert result["status"] == "budget_exhausted" and result["trace"][-1]["op"] == "lift.css"
    assert result["outputs"] == {}
