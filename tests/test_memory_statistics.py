"""Statistical and trial-level counterexamples for the frozen memory study."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from importlib import import_module
import json
from math import comb
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture(scope="module")
def reader():
    sys.path.insert(0, str(SCRIPTS))
    try:
        yield import_module("memory_study.reader")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def identity(reader, tmp_path_factory):
    # One real historical BB72 stream, without paying for an entire campaign.
    from qeclang.analysis.logicals import css_logicals
    from memory_study import producer

    path = tmp_path_factory.mktemp("identity")
    design = reader.design()
    codes = producer._codes()
    frames = {k: css_logicals(codes["bb"] if k == "mixed" else c) for k, c in codes.items()}
    data = {
        k: dict(hx=c.hx.rows, hz=c.hz.rows, x=frames[k].x, z=frames[k].z) for k, c in codes.items()
    }
    (path / "codes.json").write_bytes(reader.wire(data))
    checked = reader.codes_at(path, design)
    for spec in design["stages"]["history"]:
        if spec["key"] not in ("id-bb", "zero", "stabilizer", "logical", "wrong_syndrome"):
            continue
        ledger = producer.Ledger(path, spec)
        with ledger.stream:
            item = producer._capacity(ledger, design, "history", codes, frames)
        rows = list(reader.read_trials(path, item, spec))
        stats = reader._pairs(spec, rows, checked, True)
        reader._compare(item["stats"], stats)
        if spec["key"] == "id-bb":
            result = checked, item, rows
        else:
            expected = {"logical": "L", "wrong_syndrome": "I"}.get(spec["key"], "S")
            assert stats["arms"][1]["counts"][expected] == 1
    return result


def test_identity_and_controls(identity):
    _, item, rows = identity
    assert item["stats"]["cells"] == [59, 0, 0, 5]
    assert all(row["arms"][0] == row["arms"][1] for row in rows)


@pytest.mark.parametrize(
    "change",
    ["syndrome", "error", "identity", "decision", "fake_success", "status", "bit", "extra"],
)
def test_reclassify_paired_rows(reader, identity, change):
    codes, item, stream = identity
    rows = deepcopy(stream)
    row = next(r for r in rows if r["arms"][0]["label"] == "L")
    if change == "identity":
        row["arms"][1]["iterations"][0] = 0
        row["arms"][1]["iterations"][1] = 0
    elif change == "error":
        row["error"][0] ^= 1
    else:
        for arm in row["arms"]:
            if change == "decision":
                arm["correction"][0] ^= 1
            elif change == "fake_success":
                arm.update(label="S", bits=0)
            elif change == "syndrome":
                arm["syndrome"].reverse()
                arm["syndrome"][0] ^= 1
            elif change == "status":
                arm["status"][1] = "timeout"
            elif change == "bit":
                arm["bits"] ^= 1
            else:
                arm["checked"] = True
    with pytest.raises(ValueError):
        reader._pairs(item["request"], rows, codes, True)


@pytest.mark.parametrize(
    "change", ["drop", "swap", "repeat", "excess", "digest", "large", "bool", "truncate"]
)
def test_stream_even_with_new_hash(tmp_path, reader, identity, change):
    _, item, rows = identity
    spec = item["request"]
    lines = [reader.wire(r) + b"\n" for r in rows]
    if change == "drop":
        lines.pop()
    elif change == "swap":
        lines[0], lines[1] = lines[1], lines[0]
    elif change == "repeat":
        lines[1] = lines[0]
    elif change == "excess":
        lines.append(lines[0])
    elif change == "large":
        lines[0] = b"x" * reader.ROW.max_bytes + b"\n"
    elif change == "bool":
        lines[0] = b'{"i":false}\n'
    elif change == "truncate":
        lines[-1] = lines[-1][:-1]
    raw = b"".join(lines)
    (tmp_path / (spec["key"] + ".jsonl")).write_bytes(raw)
    h = "f" * 64 if change == "digest" else sha256(raw).hexdigest()
    with pytest.raises(ValueError, match="trial"):
        list(reader.read_trials(tmp_path, dict(item, sha256=h), spec))


def test_small_interval_oracle(reader):
    for n in range(1, 10):
        for m in (1, 3, 4):
            for k in range(n + 1):
                a, b = reader._interval(k, n, m)
                tail = 0.05 / (4 * m)

                def mass(p, i):
                    return comb(n, i) * p**i * (1 - p) ** (n - i)

                if k:
                    assert sum(mass(a, i) for i in range(k, n + 1)) == pytest.approx(tail)
                else:
                    assert a == 0
                if k < n:
                    assert sum(mass(b, i) for i in range(k + 1)) == pytest.approx(tail)
                else:
                    assert b == 1
                lo, hi = reader._interval(k, n, m, True)
                assert lo <= a + 1e-14 and hi >= b - 1e-14
    assert reader._wilson(0, 10, 0.95) == pytest.approx([0.0, 0.2775327998628892])


def test_cp_against_beta_inversion(reader):
    pytest.importorskip("scipy.special")
    from memory_study.producer import _effect

    for a, b, n, m in [
        (0, 0, 2000, 4),
        (59, 91, 2000, 4),
        (17, 16, 128, 4),
        (10000, 7888, 10000, 1),
    ]:
        reader._compare(_effect(a, b, n, m), reader.effect(a, b, n, m))


def test_compiled_decoder_matches_native(reader):
    pytest.importorskip("numba")
    from memory_study.minsum import SerialBP
    from qeclang.algebra import BinaryMatrix

    config = reader.design()["options"]["dem"]
    checks = BinaryMatrix((7, 13, 14, 7), 4)
    decoder = SerialBP(checks, [0.01, 0.02, 0.1, 0.12], config)
    observed = set()
    for d in range(16):
        decision = decoder.decode(d)
        decoder.compare(d, decision)
        observed.add(decision[2])
    assert observed == {"converged", "not_converged"}
    with pytest.raises(ValueError):
        decoder.decode(16)
    with pytest.raises(ValueError):
        SerialBP(checks, [0.1] * 4, dict(config, fallback="osd0"))


def _shot(**updates):
    row = dict(
        i=0, d=1, o=1, word="0x1", guess=1, bits=0, iterations=[1], status=["converged"], label="S"
    )
    row.update(updates)
    return row


def _tally(reader, row, ideal=False):
    # Two detectors and one observable. The first event flips D0 and L0.
    label, bits = reader._shot(row, [5, 6], [1], 3, ideal)
    result = reader.Tally(1)
    result.add(row, label, bits)
    return result.result()


def test_independent_shot_controls(reader):
    zero = _shot(d=0, o=0, word="0x0", guess=0, iterations=[0])
    assert _tally(reader, zero, True)["counts"]["S"] == 1
    logical = dict(zero, o=1, bits=1, label="L")
    assert _tally(reader, logical)["conditional"] == 1
    assert _tally(reader, _shot())["failure"] == 0
    invalid = _shot(word="0x0", label="I", guess=None, bits=None)
    refusal = dict(invalid, status=["not_converged"], label="R", iterations=[30])
    for r in (invalid, refusal):
        stats = _tally(reader, r)
        assert stats["failure"] == stats["counts"][r["label"]] == 1
        assert stats["conditional"] is None
    with pytest.raises(ValueError, match="ideal"):
        _tally(reader, logical, True)


@pytest.mark.parametrize(
    "edit",
    [
        dict(guess=0),
        dict(word="0x2"),
        dict(word="0x8"),
        dict(o=0),
        dict(o=2),
        dict(d=2),
        dict(d=4),
        dict(bits=1),
        dict(label="D"),
        dict(checked=True),
        dict(iterations=[True]),
        dict(iterations=[31]),
        dict(status=["timeout"]),
        dict(status=["not_converged"], iterations=[30], guess=None, bits=None, label="R"),
    ],
)
def test_false_classification(reader, edit):
    with pytest.raises(ValueError):
        _tally(reader, _shot(**edit))


@pytest.mark.parametrize(
    "edit",
    [
        dict(counts=dict(D=0, R=0, I=0, L=1, S=0)),
        dict(failure=0.4),
        dict(conditional=None),
        dict(n=True),
        dict(n=0),
        dict(wilson=[0.0, 0.1]),
        dict(verified=True),
        dict(weights=[0, 1]),
    ],
)
def test_summary_is_not_a_verdict(reader, edit):
    expected = _tally(reader, _shot())
    with pytest.raises(ValueError):
        reader._compare(dict(expected, **edit), expected)


@pytest.mark.parametrize(
    "value", [b'{"a":0,"a":0}', b'{"x":NaN}', b"1e999", b"{} ", b"{", b"[" * 18, b"9" * 50]
)
def test_strict_input(reader, value):
    with pytest.raises(ValueError):
        reader.parse(value)


def _run(*args, timeout=15):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", SCRIPTS / "memory_statistics.py", *args],
        capture_output=True,
        timeout=timeout,
    )


def test_register_without_site_packages(reader):
    result = _run("register")
    assert result.returncode == 0 and result.stderr == b""
    assert sha256(result.stdout).hexdigest() == reader.DESIGN
    assert json.loads(result.stdout) == reader.design()


def test_stream_derivation(reader):
    plan = reader.design()
    reader._check_seeds(plan)
    plan["stages"]["confirm"][-1]["batches"][-1]["seed"] += 1
    with pytest.raises(ValueError, match="random stream"):
        reader._check_seeds(plan)


def _timings(plan, seconds):
    records = [dict(event="prepared", elapsed=1.0)]
    for i, spec in enumerate(plan["stages"]["pilot"], 1):
        timing = dict(sample=0.1, archive=0.1, decode=seconds)
        if spec["p"] != "0":
            timing["reference_bp"] = 1.0
        records.append(
            dict(event="complete", key=spec["key"], elapsed=40.0 * i, seconds=35.0, timing=timing)
        )
    records.append(dict(event="archived", elapsed=40.0 * len(records)))
    return records


def test_confirmation_requires_full_pilot_and_budget(reader, tmp_path):
    from memory_study.producer import _confirmation_budget

    plan = reader.design()
    path = tmp_path / "pilot"
    path.mkdir()
    log = path / "timing.jsonl"

    def save(seconds):
        records = _timings(plan, seconds)
        log.write_bytes(b"".join(reader.wire(r) + b"\n" for r in records))

    save(30.0)
    _confirmation_budget(tmp_path, plan)
    save(30.72)
    _confirmation_budget(tmp_path, plan)
    save(31.0)
    with pytest.raises(ValueError, match="confirmation budget"):
        _confirmation_budget(tmp_path, plan)
    log.write_bytes(b"")
    with pytest.raises(ValueError, match="incomplete pilot"):
        _confirmation_budget(tmp_path, plan)


@pytest.mark.parametrize(
    "fault",
    [
        "missing LF",
        "truncated",
        "interrupted",
        "header",
        "extra",
        "swapped",
        "elapsed",
        "seconds",
        "missing sample",
        "unexpected reference",
        "decode",
        "archive",
        "reference_bp",
        "sample",
        "infinite",
        "bad timing",
        "extra field",
        "missing reference",
    ],
)
def test_pilot_log_shape(reader, tmp_path, fault):
    from memory_study.producer import _confirmation_budget

    plan = reader.design()
    records = _timings(plan, 4.0)
    noisy = records[5]
    if fault == "interrupted":
        records[-1]["event"] = "interrupted"
    elif fault == "header":
        records[0]["event"] = "complete"
    elif fault == "extra":
        records[-1]["other"] = True
    elif fault == "swapped":
        records[1], records[2] = records[2], records[1]
    elif fault == "elapsed":
        records[-1]["elapsed"] = records[-2]["elapsed"]
    elif fault == "seconds":
        records[1]["seconds"] = True
    elif fault == "missing sample":
        del records[1]["timing"]["sample"]
    elif fault == "unexpected reference":
        records[1]["timing"]["reference_bp"] = 1.0
    elif fault == "missing reference":
        del noisy["timing"]["reference_bp"]
    elif fault == "bad timing":
        records[2]["timing"] = None
    elif fault == "extra field":
        noisy["cached"] = True
    elif fault in noisy["timing"]:
        noisy["timing"][fault] = {"decode": True, "archive": -1, "sample": 0, "reference_bp": True}[
            fault
        ]
    raw = b"".join(reader.wire(r) + b"\n" for r in records)
    if fault == "truncated":
        raw = raw[:-4] + b"\n"
    elif fault == "missing LF":
        raw = raw[:-1]
    elif fault == "infinite":
        raw = raw.replace(b'"decode":4.0', b'"decode":1e999')
    path = tmp_path / "pilot"
    path.mkdir()
    (path / "timing.jsonl").write_bytes(raw)
    with pytest.raises(ValueError):
        _confirmation_budget(tmp_path, plan)


def test_circuit_score_is_checked_independently(reader):
    pytest.importorskip("numba")
    from memory_study.circuit import _score

    cases = [
        (0, 0, (0, 0, "converged"), "S"),
        (0, 1, (0, 0, "converged"), "L"),
        (1, 0, (0, 1, "converged"), "I"),
        (1, 0, (0, 30, "not_converged"), "R"),
        (1, 1, (1, 1, "converged"), "S"),
    ]
    for d, o, decision, expected in cases:
        row = dict(i=0, **_score([5, 6], [1], d, o, decision))
        assert _tally(reader, row)["counts"][expected] == 1


def test_pool_only_complete_equal_arms(reader):
    totals = {}
    graphs = {"target-z": ([5, 6], [1], 3, ()), "a2-z": ([5, 6], [1], 3, ())}
    for code in ("a2", "target"):
        spec = dict(code=code, basis="z", p="0.001")
        reader._shots(spec, [_shot() for _ in range(128)], graphs, totals)
    assert reader._differences(totals, "pilot")["z-0.001"] == reader.effect(0, 0, 128, 4)
    with pytest.raises(ValueError, match="arm size"):
        reader._differences(totals, "confirm")
    reader._shots(spec, [_shot()], graphs, totals)
    with pytest.raises(ValueError, match="arm size"):
        reader._differences(totals, "pilot")


@pytest.mark.parametrize(
    "change",
    [
        "seed",
        "budget",
        "batch",
        "table",
        "stats",
        "trial_digest",
        "version",
        "previous",
        "design",
        "input",
        "extra",
        "digest",
        "large",
    ],
)
def test_resealed_first_condition(reader, identity, tmp_path, change):
    codes, item, rows = deepcopy(identity)
    path = tmp_path / "private-marker"
    stage = path / "history"
    stage.mkdir(parents=True)
    raw_codes = {k: {f: v[f] for f in ("hx", "hz", "x", "z")} for k, v in codes.items()}
    if change == "input":
        raw_codes["bb"]["hx"].reverse()
    (stage / "codes.json").write_bytes(reader.wire(raw_codes))
    (stage / "id-bb.jsonl").write_bytes(b"".join(reader.wire(r) + b"\n" for r in rows))
    index = dict(
        schema=reader.SCHEMA,
        stage="history",
        design=reader.DESIGN,
        previous=None,
        conditions=[item] + [{}] * (len(reader.design()["stages"]["history"]) - 1),
        effects={},
    )
    reason = "binding"
    if change in ("seed", "budget"):
        item["request"]["seed" if change == "seed" else "n"] += 1
    elif change == "batch":
        item["batches"][0]["completed"] -= 1
    elif change == "table":
        item["stats"]["joint"][4][4] += 1
        reason = "count"
    elif change == "stats":
        item["stats"]["arms"][0]["rates"]["S"] = 0.125
        reason = "statistic"
    elif change == "trial_digest":
        item["sha256"] = "0" * 64
        reason = "trial digest"
    elif change == "version":
        index["schema"] = "future"
    elif change == "previous":
        index["previous"] = "0" * 64
        reason = "ancestor"
    elif change == "design":
        index["design"] = "f" * 64
    elif change == "extra":
        index["inspected"] = True
        reason = "index"
    raw = reader.wire(index)
    if change == "large":
        raw = b" " * (reader.INDEX.max_bytes + 1)
        reason = "byte limit"
    h = sha256(raw).hexdigest()
    if change == "digest":
        h = "0" * 64
        reason = "commitment"
    (stage / "index.json").write_bytes(raw)
    with pytest.raises(ValueError, match=reason):
        reader.inspect(path, "history", h)
    proc = _run("inspect", "history", path, "--digest", h)
    assert proc.returncode != 0 and proc.stdout == b""
    assert json.loads(proc.stderr)["status"] == "rejected"
    assert len(proc.stderr) < 160 and b"private-marker" not in proc.stderr
    assert str(path).encode() not in proc.stderr


def test_joint_parity_includes_observables(reader):
    # D0 and L0 are defined by the same bit, even for a refused shot.
    row = _shot(
        word="0x0", status=["not_converged"], iterations=[30], guess=None, label="R", bits=None
    )
    assert reader._shot(row, [1], [1], 1, False) == ("R", None)
    with pytest.raises(ValueError, match="parity"):
        reader._shot(dict(row, o=0), [1], [1], 1, False)


@pytest.mark.parametrize("name,count", [("target", 15), ("a2", 14)])
@pytest.mark.parametrize("basis", ["x", "z"])
def test_measurement_relations_without_archive(reader, name, count, basis):
    from qeclang.circuits import css_memory
    from qeclang.constructions.records import from_dict

    code = from_dict(json.loads(reader.manifest(name))).lower(
        max_bits=19845, max_blocks=4, max_sites=126
    )
    ir = css_memory(code, basis=basis, rounds=3)
    relations = reader._measurement_relations(
        dict(detectors=ir.detectors, observables=ir.observables)
    )
    assert len(relations) == count
    for mask in relations:
        counts = Counter(
            m
            for i, indices in enumerate(ir.detectors + ir.observables)
            if mask >> i & 1
            for m in indices
        )
        assert counts and all(n % 2 == 0 for n in counts.values())
    if (name, basis) == ("target", "z"):
        # First recorded pilot refusal. The syndrome is nonzero in both cases.
        d = 21153791001518892279470101921897912794746090634717297690552350117242922149686160599740311754193755051523282343804599745380866
        flips = d | (434435635 << 441)
        assert not any((mask & flips).bit_count() % 2 for mask in relations)
        assert sum((mask & (flips ^ (1 << 63))).bit_count() % 2 for mask in relations) == 10


def test_decision_limit_does_not_evict(reader):
    table = reader.Decisions(reader.design())
    for i in range(table.LIMIT):
        table._record(i, 0)
    table._record(0, 0)
    with pytest.raises(ValueError, match="decision table limit"):
        table._record(table.LIMIT, 0)
    with pytest.raises(ValueError, match="deterministic"):
        table._record(0, 1)


def test_repeat_decision_across_batches(reader):
    spec = dict(code="target", basis="z", p="0.001", repeat=0)
    graph = {"target-z": ([5, 6], [1], 3, ())}
    rows = [_shot(i=i) for i in range(128)]
    # A different hidden truth changes the outcome at the batch boundary.
    rows.append(_shot(i=128, o=0, bits=1, label="L"))
    assert reader._shots(spec, rows, graph, {})["counts"]["L"] == 1
    for bad in (
        _shot(iterations=[2]),
        _shot(word="0x6", guess=0, o=0),
        _shot(
            word="0x0", iterations=[30], status=["not_converged"], guess=None, bits=None, label="R"
        ),
    ):
        with pytest.raises(ValueError, match="deterministic"):
            reader._shots(spec, rows + [bad], graph, {})


def test_across_repetitions_and_priors(reader):
    decisions = reader.Decisions(reader.design())
    graph = {"target-z": ([5, 6], [1], 3, ())}
    spec = dict(code="target", basis="z", p="0.001", repeat=0)
    reader._shots(spec, [_shot()], graph, {}, decisions)
    second = dict(spec, repeat=1)
    reader._shots(second, [_shot(o=0, bits=1, label="L")], graph, {}, decisions)
    reader._shots(dict(second, p="0.0001"), [_shot(iterations=[2])], graph, {}, decisions)
    with pytest.raises(ValueError, match="deterministic"):
        reader._shots(second, [_shot(iterations=[2])], graph, {}, decisions)


def test_one_visible_sector_with_other_syndrome_changed(reader, identity):
    _, _, rows = identity
    decisions = reader.Decisions(reader.design())
    first = rows[0]["arms"][0]
    decisions.css("bb", 0.05, first)
    # X correction depends on sz only. A distinct sx must not hide a conflict.
    other = deepcopy(first)
    other["syndrome"][0] ^= 1
    other["correction"][0] ^= 1
    decisions.css("mixed", 0.05, other)
    decisions.css("bb", 0.03, other)
    with pytest.raises(ValueError, match="deterministic"):
        decisions.css("bb", 0.05, other)


@pytest.fixture(scope="module")
def archive():
    path = os.environ.get("QECLANG_MEMORY_ARCHIVE")
    if not path:
        pytest.skip("set QECLANG_MEMORY_ARCHIVE to a complete frozen study archive")
    return Path(path)


def test_real_archive_resealed(tmp_path, reader, archive):
    """Exercise saved records only. Generation and sampling are never needed here."""
    for stage in ("history", "holdout", "pilot"):
        shutil.copytree(archive / stage, tmp_path / stage)
    pilot = tmp_path / "pilot"
    original = (pilot / "index.json").read_bytes()
    pin = sha256(original).hexdigest()
    index = json.loads(original)
    key = "pilot-target-z-S-0.001-r0"
    path = pilot / (key + ".jsonl")
    lines = path.read_bytes().splitlines()
    sample = json.loads(lines[0])
    assert sample["i"] == 0 and sample["label"] == "R"
    detectors = json.loads((pilot / "target-z.json").read_bytes())["body"]["ir"]["detectors"]
    # A fixed witness independent of the checker's choice of elimination pivots.
    mask = int(
        "4c17550c5368c000982eaa18a6d18000000000000000000260baa8629b460000"
        "000000000000000982eaa18a6d18000000000000000",
        16,
    )
    assert mask.bit_count() == 88 and mask & (1 << 63)
    counts = Counter(m for j, row in enumerate(detectors) if mask >> j & 1 for m in row)
    assert Counter(counts.values()) == {2: 154, 4: 11}
    assert (sample["d"] & mask).bit_count() % 2 == 0
    bad = dict(sample, d=sample["d"] ^ (1 << 63))
    assert (bad["d"] & mask).bit_count() % 2 == 1
    item = next(r for r in index["conditions"] if r["request"]["key"] == key)

    def reseal(row):
        lines[0] = reader.wire(row)
        data = b"\n".join(lines) + b"\n"
        path.write_bytes(data)
        item["sha256"] = sha256(data).hexdigest()
        raw = reader.wire(index)
        (pilot / "index.json").write_bytes(raw)
        return sha256(raw).hexdigest()

    def inspect(h):
        return _run("inspect", "pilot", tmp_path, "--digest", h, timeout=180)

    new = reseal(bad)
    assert pin != new
    for expected in (pin, new):
        proc = inspect(expected)
        assert proc.returncode == 1 and not proc.stdout
        assert json.loads(proc.stderr)["status"] == "rejected"
    assert reseal(sample) == pin
    good = inspect(pin)
    assert good.returncode == 0 and json.loads(good.stdout)["status"] == "checked"


def test_real_decision_conflicts(reader, archive):
    plan = reader.design()

    def saved(stage, key):
        s = next(x for x in plan["stages"][stage] if x["key"] == key)
        return s, list(
            map(json.loads, (archive / stage / (key + ".jsonl")).read_bytes().splitlines())
        )

    codes = reader.codes_at(archive / "history", plan)
    spec, rows = saved("history", "history-bb72-1")
    assert rows[2]["arms"] == rows[30]["arms"]
    assert reader._pairs(spec, rows, codes, True)["cells"] == [998, 0, 0, 2]
    arm = rows[30]["arms"][1]
    arm["correction"][0] ^= codes["mixed"]["x"][0]
    arm.update(label="L", bits=1)
    assert reader._arm(codes["mixed"], rows[30]["error"], arm, None) == ("L", 1)
    with pytest.raises(ValueError, match="deterministic"):
        reader._pairs(spec, rows, codes, True)
    graphs = reader._graphs(archive / "pilot", plan)
    spec, rows = saved("pilot", "pilot-a2-x-S-0.001-r0")
    assert dict(rows[37], i=122) == rows[122]
    assert reader._shots(spec, rows, graphs, {})["counts"]["S"] == 20
    rows[122].update(
        word="0x0", status=["not_converged"], iterations=[30], guess=None, bits=None, label="R"
    )
    with pytest.raises(ValueError, match="deterministic"):
        reader._shots(spec, rows, graphs, {})
    for stage, key in (
        ("pilot", "pilot-target-z-S-0.001-r0"),
        ("confirm", "confirm-target-z-S-0.001-r0"),
    ):
        spec, rows = saved(stage, key)
        sample = rows[0 if stage == "pilot" else 2]
        reader._shots(spec, [sample], graphs, {})
        bad = dict(
            sample,
            d=sample["d"] ^ (1 << 63),
            status=["not_converged"],
            iterations=[30],
            guess=None,
            bits=None,
            label="R",
        )
        with pytest.raises(ValueError, match="parity"):
            reader._shots(spec, [bad], graphs, {})
