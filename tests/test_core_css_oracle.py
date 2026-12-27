"""Physical-coordinate checks for six small, ordered, packed CSS presentations.

Pairing and traversal observations here are limited to these fixtures. All have
k <= 1. See tests/test_analysis.py for a two-pair example and tests/test_frame_io.py
for sparse frame import. The subject here is the packed css_logicals result.
"""
import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from itertools import product

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis import css_distance, css_logicals
from qeclang.analysis.certificate_io import certificate_record, verify_certificate_record
from qeclang.analysis.certificates import LogicalWitness, certify_rank, verify_css_logical, verify_rank
from qeclang.analysis.low_weight import certify_low_weight, check_low_weight
from qeclang.analysis.syndrome_branch import certify_syndrome_branch
from qeclang.analysis.syndrome_branch_check import check_syndrome_branch
from qeclang.codes import CSSCode
from qeclang.workflow import ExecutionLimits, Program, execute, inspect_run


# Site zero is on the left. Keep the repeated generators and zero checks in place.
_UNITS = (
    (0, 0, 0, 0, 0, 1, 0),
    (0, 0, 0, 0, 0, 0, 1),
    (0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 1, 0),
    (0, 0, 0, 0, 0, 0, 1),
)
_CYCLE = (
    (1, 1, 0, 0, 0, 0, 0),
    (0, 1, 1, 0, 0, 0, 0),
    (0, 0, 1, 1, 0, 0, 0),
    (0, 0, 0, 1, 1, 0, 0),
    (1, 0, 0, 0, 1, 0, 0),
    (0, 0, 0, 0, 0, 0, 0),
)
_REP = ((1, 1, 0), (0, 1, 1))
# Width, Hx, Hz, rank controls, distance controls.
_CASES = {
    "empty": (0, (), (), (0, 0), (None, None)),
    "bell": (2, ((1, 1),), ((1, 1),), (1, 1), (None, None)),
    "rep": (3, (), _REP, (0, 2), (3, 1)),
    "rep-swap": (3, _REP, (), (2, 0), (1, 3)),
    "cycle": (7, _UNITS, _CYCLE, (2, 4), (5, 1)),
    "cycle-swap": (7, _CYCLE, _UNITS, (4, 2), (1, 5)),
}
_OTHER = {"x": "z", "z": "x"}
_ROTATION = (1, 2, 3, 4, 0, 6, 5)
_STEPS = 100_000


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True)) % 2


def _syndrome(rows, word):
    return tuple(_dot(row, word) for row in rows)


def _combine(selector, rows, width):
    # Explicit width also gives the correct sum for the empty selector.
    return tuple(_dot(selector, (row[j] for row in rows)) for j in range(width))


def _span(rows, width):
    return {_combine(bits, rows, width) for bits in product((0, 1), repeat=len(rows))}


def _support(word):
    return [i for i, bit in enumerate(word) if bit]


def _digest(data, domain=b""):
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(domain + body).hexdigest()


class _Oracle:
    """Enumerate selectors and physical assignments before constructing any code."""

    def __init__(self, case):
        self.n, hx, hz, ranks, distances = _CASES[case]
        self.rows = {"x": hx, "z": hz}
        self.span = {s: _span(rows, self.n) for s, rows in self.rows.items()}
        self.rank = {s: len(space).bit_length() - 1 for s, space in self.span.items()}
        assert (self.rank["x"], self.rank["z"]) == ranks
        self.k = self.n - sum(self.rank.values())
        self.syndromes, self.kernel = {}, {}
        for s, rows in self.rows.items():
            assert len(self.span[s]) == 2 ** self.rank[s]
            table = {v: _syndrome(rows, v) for v in product((0, 1), repeat=self.n)}
            self.syndromes[s] = table
            self.kernel[s] = {v for v, syndrome in table.items() if not any(syndrome)}
            assert len(self.kernel[s]) == 2 ** (self.n - self.rank[s])
        self.logical = {}
        for s, other in _OTHER.items():
            assert self.span[s] <= self.kernel[other]
            self.logical[s] = self.kernel[other] - self.span[s]
        self.distance = {s: min(map(sum, words), default=None) for s, words in self.logical.items()}
        assert (self.distance["x"], self.distance["z"]) == distances
        self.literal = {"schema": "qeclang.code.v1", "kind": "css", "n": self.n,
                        "hx": list(map(_support, hx)), "hz": list(map(_support, hz))}
        self.source = _digest(self.literal)


# Bit i denotes site i, or equation i for an RHS (src/qeclang/algebra/binary.py).
def _pack(word):
    return sum(bit << i for i, bit in enumerate(word))


def _bits(mask, width):
    assert type(mask) is int and 0 <= mask < 2 ** width
    return tuple((mask >> i) & 1 for i in range(width))


def _code(oracle):
    hx = BinaryMatrix(tuple(map(_pack, oracle.rows["x"])), oracle.n)
    hz = BinaryMatrix(tuple(map(_pack, oracle.rows["z"])), oracle.n)
    return CSSCode(hx, hz)


def _rows(matrix, height, width):
    assert matrix.shape == (height, width)
    assert len(matrix.rows) == height
    return tuple(_bits(row, width) for row in matrix.rows)


def _identity(size):
    return tuple(tuple(int(i == j) for j in range(size)) for i in range(size))


def _check_rank(matrix, rows, n, rank):
    proof = certify_rank(matrix)
    m = len(rows)
    u = _rows(proof.u, m, rank)
    v = _rows(proof.v, rank, n)
    w = _rows(proof.w, rank, m)
    z = _rows(proof.z, n, rank)
    assert tuple(_combine(row, v, n) for row in u) == rows
    assert tuple(_combine(row, u, rank) for row in w) == _identity(rank)
    assert tuple(_combine(row, z, rank) for row in v) == _identity(rank)
    assert proof.rank == rank and verify_rank(matrix, proof)
    record = certificate_record(matrix, proof)
    assert record["claim"] == {"rank": rank}
    assert verify_certificate_record(matrix, record)

    if rows == _UNITS:
        # Each variant preserves UV and the other inverse. Mutate the portable
        # record after emission so a writer refusal cannot satisfy the check.
        bad_w = BinaryMatrix((0, *proof.w.rows[1:]), m)
        bad_z = BinaryMatrix(tuple(row & ~1 for row in proof.z.rows), rank)
        assert _combine(_bits(bad_w.rows[0], m), u, rank) != _identity(rank)[0]
        assert _combine(v[0], _rows(bad_z, n, rank), rank) != _identity(rank)[0]
        for key, factor in (("w", bad_w), ("z", bad_z)):
            assert not verify_rank(matrix, replace(proof, **{key: factor}))
            damaged = deepcopy(record)
            damaged["certificate"][key]["rows"] = list(map(hex, factor.rows))
            assert not verify_certificate_record(matrix, damaged)


@pytest.mark.parametrize("case", _CASES)
def test_packed_algebra(case):
    oracle = _Oracle(case)
    code = _code(oracle)
    n = oracle.n
    assert (code.n, code.k) == (n, oracle.k)
    frame = css_logicals(code)
    xs = tuple(_bits(x, n) for x in frame.x)
    zs = tuple(_bits(z, n) for z in frame.z)
    assert len(xs) == len(zs) == oracle.k
    assert tuple(_syndrome(zs, x) for x in xs) == _identity(oracle.k)
    for sector, matrix, reps, duals in (("x", code.hx, xs, zs), ("z", code.hz, zs, xs)):
        rows, rank = oracle.rows[sector], oracle.rank[sector]
        assert _rows(matrix, len(rows), n) == rows
        assert matrix.rank() == rank
        assert _span(_rows(matrix.row_basis(), rank, n), n) == oracle.span[sector]
        assert _span(_rows(matrix.nullspace(), n - rank, n), n) == oracle.kernel[sector]
        table = oracle.syndromes[sector]
        for word, syndrome in table.items():
            assert matrix.contains(_pack(word)) == (word in oracle.span[sector])
            assert _bits(matrix.matvec(_pack(word)), len(rows)) == syndrome
        image = set(table.values())
        for rhs in product((0, 1), repeat=len(rows)):
            if rhs in image:
                solution = _bits(matrix.solve(_pack(rhs)), n)
                assert _syndrome(rows, solution) == rhs
            else:
                with pytest.raises(ValueError, match="inconsistent"):
                    matrix.solve(_pack(rhs))
        _check_rank(matrix, rows, n, rank)
        assert _span(rows + reps, n) == oracle.kernel[_OTHER[sector]]
        for word, dual in zip(reps, duals, strict=True):
            assert word in oracle.logical[sector] and dual in oracle.logical[_OTHER[sector]]
            pair = LogicalWitness(sector, _pack(word), _pack(dual), sum(word))
            assert verify_css_logical(code, pair)
            assert verify_certificate_record(code, certificate_record(code, pair))
        result = css_distance(code, sector)
        assert result.distance == oracle.distance[sector]
        if oracle.k == 0:
            assert result.status == "no_logicals"
            assert result.lower_bound is result.upper_bound is result.witness is None
        else:
            assert result.status == "exact"
            word = _bits(result.witness, n)
            assert word in oracle.logical[sector]
            assert result.lower_bound == result.upper_bound == sum(word)


@pytest.mark.parametrize("case", ["cycle", "cycle-swap"])
def test_enumeration_layers(case):
    oracle = _Oracle(case)
    code = _code(oracle)
    sector = "x" if case == "cycle" else "z"
    other = _OTHER[sector]
    words = oracle.logical[sector]
    assert set(map(_pack, words)) == {31, 63, 95, 127}
    ends = (7, 28, 63, 98)
    for weight, end in enumerate(ends, 1):
        assert sum(1 <= sum(v) <= weight for v in oracle.syndromes[sector]) == end

    # Implementation regression conditional on the current initial quotient
    # witnesses (src/qeclang/analysis/distance.py). A different basis could
    # start heavier. Here no weight-five candidate needs to be visited.
    unit = css_distance(code, other, max_weight=5, max_candidates=0)
    assert unit.status == "exact" and unit.candidates == unit.searched_through == 0
    assert unit.lower_bound == unit.upper_bound == unit.distance == 1
    word = _bits(unit.witness, 7)
    assert word in oracle.logical[other] and sum(word) == 1
    allowances = [0] + [end + delta for end in ends for delta in (-1, 0, 1)]
    for cap in allowances:
        result = css_distance(code, sector, max_weight=5, max_candidates=cap)
        word = _bits(result.witness, 7)
        assert word in words and sum(word) == result.upper_bound
        assert result.lower_bound <= oracle.distance[sector] <= result.upper_bound
        completed = sum(end <= result.candidates for end in ends)
        assert result.searched_through == completed, cap
        assert result.lower_bound == completed + 1, cap
        # Pin the zero-visit upper and the resulting 97/98 cutoff separately.
        assert result.upper_bound == 5, cap
        assert result.candidates == min(cap, 98), cap
        if cap < 98:
            assert result.status == "budget_exhausted" and result.distance is None, cap
        else:
            assert result.status == "exact" and result.distance == 5, cap


def _record_id(record):
    body = {key: value for key, value in record.items() if key != "record_id"}
    return _digest(body, record["schema"].encode() + b"\0")


def _produce(method, code, sector, through):
    if method == "low":
        record = certify_low_weight(code, sector, through, max_steps=_STEPS)
        version = (1, 1, 2, 3, 3)[through - 1]
        assert record["schema"] == f"qeclang.low_weight.v{version}"
        reader = check_low_weight
    else:
        assert method in ("branch", "sym")
        permutations = [_ROTATION] if method == "sym" else []
        record = certify_syndrome_branch(code, sector, through, permutations=permutations,
                                         max_steps=_STEPS)
        assert record["schema"] == "qeclang.syndrome_branch.v1"
        assert record["permutations"] == [list(p) for p in permutations]
        reader = check_syndrome_branch
    assert (record["sector"], record["through"]) == (sector, through)
    assert record["record_id"] == _record_id(record)
    return record, reader


def _check_witness(oracle, sector, witness, through):
    assert witness["source"] == oracle.source
    cert = witness["certificate"]
    word = _bits(int(cert["operator"], 16), oracle.n)
    dual = _bits(int(cert["dual"], 16), oracle.n)
    assert cert["sector"] == sector
    # Both logical sets already require closure and exclude the respective span.
    assert word in oracle.logical[sector] and dual in oracle.logical[_OTHER[sector]]
    assert _dot(word, dual) == 1
    assert sum(word) == cert["weight"] <= through
    assert witness["claim"] == {"sector": sector, "distance_upper_bound": sum(word)}
    return sum(word)


def _check_refusal(result, status):
    assert result.status == status, result
    assert result.source is result.sector is result.excluded_through is result.upper_bound is None


def _check_reader_limit(reader, code, record, checked):
    # Charge the reader's own traversal, independently of the producer's steps.
    assert checked.steps > 1
    assert reader(code, record, max_steps=checked.steps) == checked
    short = reader(code, record, max_steps=checked.steps - 1)
    _check_refusal(short, "budget_exhausted")
    assert 0 < short.steps <= checked.steps - 1


def _check_depth(oracle, code, method, sector, through):
    record, reader = _produce(method, code, sector, through)
    checked = reader(code, record, max_steps=_STEPS)
    assert checked.source == record["source"] == oracle.source, checked
    assert checked.sector == sector and checked.reason is None
    if any(sum(v) <= through for v in oracle.logical[sector]):
        assert record["status"] == "found" and record["memberships"] is None
        assert checked.status == "checked_witness" and checked.excluded_through is None
        weight = _check_witness(oracle, sector, record["witness"], through)
        assert verify_certificate_record(code, record["witness"])
        assert record["claim"] == {"predicate": "distance_upper_bound", "upper_bound": weight}
        assert checked.upper_bound == weight  # A found word need not be minimum.
        if oracle.distance[sector] == through == 5:
            assert int(record["witness"]["certificate"]["operator"], 16) == 31
    else:
        assert record["status"] == "excluded" and record["witness"] is None
        assert record["claim"] == {"predicate": "nontrivial_weight_exclusion", "through": through}
        assert checked.status == "checked_exclusion" and checked.upper_bound is None
        assert checked.excluded_through == through
    return record, reader, checked


@pytest.mark.parametrize("method", ["low", "branch", "sym"])
def test_exclusion_coverage(method):
    cases = ("cycle", "cycle-swap") if method == "sym" else tuple(_CASES)
    counts = Counter()
    for case in cases:
        oracle = _Oracle(case)
        code = _code(oracle)
        for sector, through in product(("x", "z"), range(1, 6)):
            try:
                record, reader, checked = _check_depth(oracle, code, method, sector, through)
                if (case, sector, through) == ("cycle", "x", 4) and method != "branch":
                    _check_reader_limit(reader, code, record, checked)
            except AssertionError as error:
                error.add_note(f"{case}/{sector}/t{through}")
                raise
            counts[checked.status] += 1
    exclusions, witnesses = (8, 12) if method == "sym" else (32, 28)
    assert counts == {"checked_exclusion": exclusions, "checked_witness": witnesses}


def _cycle_stars(oracle):
    # docs/analysis/distance/half_support.md specifies weight then site-tuple order.
    table = oracle.syndromes["z"]
    small = sorted((v for v in table if sum(v) <= 2), key=lambda v: (sum(v), _support(v)))
    representatives, targets = {}, []
    for word in small:
        rep = representatives.setdefault(table[word], word)
        if rep != word:
            targets.append(_pack(word) ^ _pack(rep))
    assert (len(small), len(representatives), len(targets)) == (29, 16, 13)
    # The first odd query {0,1,2} meets the representative {3,4}.
    triple, pair = _bits(7, 7), _bits(24, 7)
    assert table[triple] == table[pair] == (0, 0, 1, 0, 1, 0)
    assert representatives[table[triple]] == pair
    assert _pack(triple) ^ _pack(pair) == 31
    return targets


def _depth_four(oracle, code, method):
    record, reader, checked = _check_depth(oracle, code, method, "x", 4)
    assert checked.excluded_through == 4
    stock = record["memberships"]
    if method == "low":
        targets = _cycle_stars(oracle)
        coefficients = stock
    else:
        # Rotation preserves raw multiplicities. The first orbit forces all
        # five cycle sites (31). The second supplies the stabilizer leaf 32.
        assert method == "sym"
        for rows in oracle.rows.values():
            images = [tuple(sorted(_ROTATION[i] for i in _support(row))) for row in rows]
            assert Counter(images) == Counter(tuple(_support(row)) for row in rows)
        targets = [int(entry["operator"], 16) for entry in stock]
        assert targets == [32]
        coefficients = [entry["generators"] for entry in stock]
    for indices, target in zip(coefficients, targets, strict=True):
        assert indices and indices == sorted(set(indices))
        assert 0 <= indices[0] <= indices[-1] < len(_UNITS)
        selector = tuple(int(i in indices) for i in range(len(_UNITS)))
        assert _pack(_combine(selector, _UNITS, 7)) == target
    return record, reader, checked


@pytest.mark.parametrize("method", ["low", "sym"], ids=["v3", "sym"])
def test_false_promotion(method):
    oracle = _Oracle("cycle")
    code = _code(oracle)
    original, reader, checked = _depth_four(oracle, code, method)
    assert {_pack(v) for v in oracle.logical["x"] if sum(v) <= 5} == {31}

    # Change only the historical step count, then independently change both
    # depth fields on the original. Neither edit changes the membership stock.
    assert original["steps"] > 0
    history = dict(original, steps=0)
    history["record_id"] = _record_id(history)
    assert history["record_id"] != original["record_id"]
    assert reader(code, history, max_steps=_STEPS) == checked

    promoted = deepcopy(original)
    promoted["through"] = promoted["claim"]["through"] = 5
    promoted["record_id"] = _record_id(promoted)
    assert promoted["record_id"] not in (original["record_id"], history["record_id"])
    assert promoted["schema"] == original["schema"]
    assert promoted["memberships"] == original["memberships"] != []
    # The public reasons identify the failed obligation, without reporting
    # its mask. Give each deeper traversal a fresh, ample step allowance.
    rejected = reader(code, promoted, max_steps=_STEPS)
    _check_refusal(rejected, "invalid_record")
    if method == "low":
        assert rejected.reason == "membership proof is missing a regenerated obligation"
    else:
        assert rejected.reason == "missing stabilizer membership for a regenerated zero-syndrome leaf"


def _run(oracle, nodes, limits):
    literal = dict(id="code", op="css.literal", inputs=[], params={"code": oracle.literal})
    program = Program.from_dict({"schema": "qeclang.program.v1", "nodes": [literal, *nodes],
                                 "outputs": [node["id"] for node in nodes]})
    run = execute(program, limits=limits)
    assert run["status"] == "completed", run["trace"][-1]
    review = inspect_run(program, run)
    assert review["status"] == "checked", review
    return run, review


@pytest.mark.parametrize("method", ["low", "sym", "raw"], ids=["v3", "sym", "raw"])
def test_distance_joins(method):
    oracle = _Oracle("cycle")
    if method == "raw":
        params = dict(sector="x", max_weight=5, max_candidates=128)
        raw = dict(id="raw", op="css.distance", inputs=["code"], params=params)
        run, review = _run(oracle, [raw], ExecutionLimits())
        report = run["artifacts"][run["outputs"]["raw"]]["payload"]
        assert report["source"] == oracle.source and report["sector"] == "x"
        assert report["status"] == "exact" and report["lower_bound"] == report["upper_bound"] == 5
        word = _bits(report["witness"], 7)
        assert word in oracle.logical["x"] and sum(word) == 5
        assert review["reported_distance_nodes"] == ["raw"] and review["claims"] == []
        return

    code = _code(oracle)
    proof, _, checked = _depth_four(oracle, code, method)
    wx = certificate_record(code, LogicalWitness("x", 31, 1, 5))
    wz = certificate_record(code, LogicalWitness("z", 1, 31, 1))
    assert wx["certificate"] == dict(sector="x", operator="0x1f", dual="0x1", weight=5)
    assert wz["certificate"] == dict(sector="z", operator="0x1", dual="0x1f", weight=1)
    assert _check_witness(oracle, "x", wx, 5) == 5
    assert _check_witness(oracle, "z", wz, 1) == 1
    nodes = [
        dict(id="exclude", op="css.import_exclusion", inputs=["code"], params={"record": proof}),
        dict(id="wx", op="css.import_witness", inputs=["code"], params={"certificate": wx}),
        dict(id="wz", op="css.import_witness", inputs=["code"], params={"certificate": wz}),
        dict(id="dx", op="css.combine_distance", inputs=["code", "exclude", "wx"], params={}),
        dict(id="dz", op="css.witness_distance", inputs=["code", "wz"], params={}),
        dict(id="full", op="css.full_distance", inputs=["code", "dx", "dz"], params={}),
    ]
    limits = ExecutionLimits(max_candidates=0, max_exclusion_steps=0, max_basis_bits=0)
    run, review = _run(oracle, nodes, limits)
    assert run["ledger"]["used"]["exclusion_verify_steps"] == 2 * checked.steps
    assert review["reader_usage"]["exclusion_verify_steps"] == checked.steps
    assert review["reported_distance_nodes"] == []

    # Bind every premise to its actual typed artifact (src/qeclang/workflow/artifacts.py).
    # The two proofs give the same X interval but different exclusion evidence.
    def evidence(node, sector, kind, payload):
        key = _digest({"schema": "qeclang.workflow.artifact.v1", "kind": kind, "payload": payload})
        assert run["outputs"][node] == key
        assert run["artifacts"][key]["payload"] == payload
        return dict(node=node, sector=sector, scope="instance", source=oracle.source, evidence=key)

    def interval(node, sector, value, premises):
        payload = dict(schema="qeclang.workflow.distance_claim.v1", source=oracle.source,
                       sector=sector, status="exact", lower_bound=value, upper_bound=value)
        binding = evidence(node, sector, "distance_claim", payload)
        predicate = "logical_distance" if sector == "pauli" else "sector_distance"
        return dict(**binding, predicate=predicate, status="exact", value=value,
                    lower_bound=value, upper_bound=value,
                    premises=[run["outputs"][name] for name in premises])

    # docs/workflows/distance.md requires both sector intervals. Checking only
    # their minimum would hide a broken X claim on this asymmetric presentation.
    assert review["claims"] == [
        dict(**evidence("exclude", "x", "exclusion", proof),
             predicate="nontrivial_weight_exclusion", through=4),
        dict(**evidence("wx", "x", "witness", wx), predicate="distance_upper_bound", bound=5),
        dict(**evidence("wz", "z", "witness", wz), predicate="distance_upper_bound", bound=1),
        interval("dx", "x", 5, ["exclude", "wx"]),
        interval("dz", "z", 1, ["wz"]),
        interval("full", "pauli", 1, ["dx", "dz"]),
    ]
