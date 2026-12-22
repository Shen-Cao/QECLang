"""Ordered known-state circuits, all single-location branches and hostile E4 packets."""

from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reader():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        return import_module("memory_checks.reader")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def producer(reader):
    stim = pytest.importorskip("stim")
    if stim.__version__ != "1.16.0":
        pytest.skip("real memory packets require Stim 1.16.0")
    pytest.importorskip("numpy")
    return import_module("memory_checks.producer")


@pytest.fixture(scope="module")
def steane(producer):
    return producer.produce("steane", "z", 1)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _seal(record):
    base = {"schema": record["schema"], "body": record["body"]}
    return {**base, "sha256": sha256(_json(base)).hexdigest()}


def test_preflight_without_stim(reader):
    for wire, why in [
        (b'{"a":1,"a":2}', "duplicate"),
        (b'{"n":NaN}', "nonfinite"),
        (b"[" * 25, "depth"),
        (b" " * 16_000_001, "max_bytes"),
        (b"{}", "envelope"),
        (b"{}\n", "noncanonical"),
    ]:
        with pytest.raises(ValueError, match=why):
            reader.inspect(wire, "steane", "x", 1)
    for args in (("steane", "x", True), ("toric2", "z", 5), ("target", "z", 4), ("a2", "y", 3)):
        with pytest.raises(ValueError, match="unsupported"):
            reader.inspect(b"", *args)


@pytest.mark.parametrize(
    "case,branches,sites,size",
    [("steane", (418, 1240), (56, 154), 1024), ("toric2", (552, 1640), (72, 200), 16384)],
)
@pytest.mark.parametrize("basis", ["x", "z"])
@pytest.mark.parametrize("rounds", [1, 3])
def test_small_physical_and_dem(producer, reader, case, branches, sites, size, basis, rounds):
    import stim

    wire = producer.produce(case, basis, rounds)
    checked = reader.inspect(wire, case, basis, rounds)
    body = json.loads(wire)["body"]
    native = stim.Circuit(body["stim"])
    dem = native.detector_error_model(
        decompose_errors=False,
        flatten_loops=False,
        allow_gauge_detectors=False,
        approximate_disjoint_errors=False,
    )
    assert str(dem) == body["model"]["text"]
    assert native.reference_sample().tolist() == body["reference"]["measurements"]
    assert checked["status"] == "checked" and checked["parity_ones"] == 0
    assert len(body["ideal"]["flips"]) == 32
    graph = checked["graph"]
    assert graph["locations"] == sites[rounds // 2]
    assert graph["locations_by_class"]["final_readout"] == body["ir"]["n_data"]
    assert sum(len(row) for _, row in body["model"]["events"]) == branches[rounds // 2]
    assert graph["mechanisms"] == dem.num_errors == graph["probabilities"]
    assert graph["silent_branches"] > 0 and graph["hyperedges"] > 0
    assert graph["isolated"] == graph["missing_logicals"] == []
    assert graph["max_probability_error"] < 2e-14
    if rounds == 1:
        assert graph["joint_outputs"] == size and graph["total_variation"] < 1e-12
    else:
        assert graph["joint_outputs"] is None


def test_zero_rate_removes_sites(producer, reader):
    wire = producer.produce("steane", "z", 1, no_storage=True)
    checked = reader.inspect(wire, "steane", "z", 1, no_storage=True)
    assert checked["dimensions"]["fault_terms_bound"] == 418 - 7 * 3
    assert checked["dem_work"] == 3970
    assert "storage" not in checked["graph"]["locations_by_class"]
    assert checked["graph"]["locations"] == 49
    with pytest.raises(ValueError, match="request"):
        reader.inspect(wire, "steane", "z", 1)


@pytest.mark.parametrize(
    "case,k,work",
    [("target", 30, [4387446, 28189350, 72058518]), ("a2", 28, [4347378, 28069650, 71859186])],
)
@pytest.mark.parametrize("basis", ["x", "z"])
@pytest.mark.parametrize("t", [1, 3, 5])
def test_order63_grid(producer, reader, case, k, work, basis, t):
    wire = producer.produce(case, basis, t)
    report = reader.inspect(wire, case, basis, t)
    assert report["dem_work"] == work[t // 2]
    assert report["dimensions"] == dict(
        n_qubits=252,
        detectors=126 * t + 63,
        measurements=126 * t + 126,
        observables=k,
        fault_terms_bound=19908 * t + 126,
    )
    assert report["per_round"] == dict(cx=1260, h=126, resets=126, ancilla_readout=126)
    body = json.loads(wire)["body"]
    source = body["source"]["body"]
    assert source["ranks"] == dict(x=(126 - k) // 2, z=(126 - k) // 2)
    assert all(len(source["checks"][s]) == 63 for s in "xz")
    assert body["ir"]["observables"] == [
        [126 * t + j for j in row] for row in source["frame"][basis + "_logicals"]
    ]
    if t == 5:
        assert report["graph"] is None and report["dem_admission"] == "budget_exhausted"
        assert body["model"] == dict(
            status="budget_exhausted",
            reason="native detector analysis exceeds max_detector_model_work",
        )
        assert report["dem_work"] > report["limit"] == 50_000_000
    else:
        assert report["dem_admission"] == "within_budget"
        graph = report["graph"]
        assert graph["locations"] == 1764 * t + 126
        assert graph["locations_by_class"] == dict(
            storage=126 * t,
            reset=126 * t,
            after_h=126 * t,
            after_cx=1260 * t,
            ancilla_readout=126 * t,
            final_readout=126,
        )
        assert graph["mechanisms"] == graph["probabilities"] > 0
        assert graph["missing_logicals"] == graph["isolated"] == []
        assert graph["hyperedges"] > 0 and graph["logical_only"] == 0
        assert sum(len(ids) for _, ids in body["model"]["events"]) == 19908 * t + 126


def test_actual_dem_gate_precedes_native_reconstruction(producer):
    from qeclang.circuits.stim_backend import CompiledCircuit, compile_detector_model, compile_stim
    from qeclang.circuits import CircuitNoise, css_memory

    _, code = producer._input("target")
    calls = []

    def trace(frame, event, arg):
        if (
            event == "call"
            and frame.f_code is CompiledCircuit.to_stim.__code__
            and frame.f_back.f_code is compile_detector_model.__code__
        ):
            calls.append(frame.f_locals["self"].measurements)

    for t in (1, 5):
        compiled = compile_stim(css_memory(code, rounds=t, noise=CircuitNoise(*[0.001] * 5)))
        prior = sys.getprofile()
        try:
            sys.setprofile(trace)
            if t == 1:
                compile_detector_model(compiled)
            else:
                with pytest.raises(ValueError, match="max_detector_model_work"):
                    compile_detector_model(compiled)
        finally:
            sys.setprofile(prior)
    assert calls == [252]


@pytest.fixture(scope="module")
def a2(producer):
    return producer.produce("a2", "x", 1)


@pytest.mark.parametrize(
    "attack,reason",
    [
        ("swap", "ordered x"),
        ("rref", "ordered z"),
        ("invert", "manifest mismatch"),
        ("invert_rows", "ordered x"),
        ("frame", "logical frame order"),
    ],
)
def test_e2_attacks(reader, a2, attack, reason):
    packet = json.loads(a2)
    source = packet["body"]["source"]
    body = source["body"]
    checks = body["checks"]
    if attack == "swap":
        checks["x"].reverse()
    elif attack == "rref":
        checks["z"] = body["rref"]["z"]
    elif attack == "invert":
        body["manifest"]["a"]["entries"][0][0] = [[0], [1], [14], [16], [22]]
    elif attack == "invert_rows":
        a = (0, 1, 14, 16, 22)
        b = (0, 3, 13, 20, 42)
        for s, first, second in (("x", a, b), ("z", b, a)):
            checks[s] = [
                sorted((r + j) % 63 for j in first) + sorted(63 + (r - j) % 63 for j in second)
                for r in range(63)
            ]
    else:
        # A mathematically valid permutation of both logical bases still changes the readout.
        for s in "xz":
            body["frame"][s + "_logicals"].reverse()
    packet["body"]["source"] = _seal(source)
    with pytest.raises(ValueError, match=reason):
        reader.inspect(_json(_seal(packet)), "a2", "x", 1)


@pytest.mark.parametrize(
    "path,value,reason",
    [
        ("request.rounds", 3, "request"),
        ("request.basis", "x", "request"),
        ("ir.n_data", 8, "IR dimensions"),
        ("summary.measurements", 12, "compilation metadata"),
        ("summary.limits.max_detector_model_work", 50000001, "compilation metadata"),
        ("summary.fault_terms_bound", True, "compilation metadata"),
        ("dem_work", 0, "DEM work"),
        ("ir.preparation.0.2", 2, "initial state"),
        ("ir.operations.0.probability", 0.0, "noise placement"),
        ("ir.detectors.0", [1], "detector boundary"),
        ("ir.detectors.8", [5, 6], "detector boundary"),
        ("ir.observables", [], "logical readout"),
        ("reference.measurements.0", 1, "reference parity"),
        ("reference.parities.9", 1, "reference parity"),
        ("reference.flips.9", 1, "converter flip"),
        ("reference.columns.12", [], "measurement event"),
        ("ideal.flips.2", "0000000001", "ideal flips"),
        ("strict.allow_gauge_detectors", True, "strict options"),
        ("strict.approximate_disjoint_errors", True, "strict options"),
        ("strict.decompose_errors", True, "strict options"),
        ("strict.flatten_loops", True, "strict options"),
        ("model.events.0.1.0", -1, "single-fault event"),
        ("model.events.0.0", 1, "single-fault event"),
        ("model.events", [], "event table"),
        ("model.status", "budget_exhausted", "strict conversion"),
        ("model.model_sha256", "fake", "imported H,L,p"),
    ],
)
def test_resealed_changes(reader, steane, path, value, reason):
    packet = json.loads(steane)
    obj = packet["body"]
    keys = [int(key) if key.isdecimal() else key for key in path.split(".")]
    for key in keys[:-1]:
        obj = obj[key]
    obj[keys[-1]] = value
    with pytest.raises(ValueError, match=reason):
        reader.inspect(_json(_seal(packet)), "steane", "z", 1)


@pytest.mark.parametrize(
    "attack,reason",
    [
        ("duplicate", "duplicate DEM"),
        ("out_of_range", "out-of-range DEM"),
        ("logical", "missing logical"),
        ("isolated", "isolated detector"),
        ("bad_p", "invalid DEM probability"),
        ("probability", "physical branches"),
        ("prep", "Stim preparation"),
        ("stim_boundary", "record references"),
        ("extra", "body"),
        ("skip", "strict options"),
        ("schema", "schema"),
    ],
)
def test_resealed_model_and_text(reader, steane, attack, reason):
    packet = json.loads(steane)
    body = packet["body"]
    model = body["model"]
    lines = model["text"].splitlines()
    if attack == "duplicate":
        lines[0] += " D0"
    elif attack == "out_of_range":
        lines[0] += " L1"
    elif attack == "logical":
        lines = [line for line in lines if " L0" not in line]
    elif attack == "isolated":
        lines = [line for line in lines if " D0" not in line]
    elif attack in ("bad_p", "probability"):
        lines[0] = "error(2) D0" if attack == "bad_p" else "error(0.125) D0"
        if attack == "probability":
            import stim
            from qeclang.circuits.stim_dem import import_detector_model

            replacement = stim.DetectorErrorModel("\n".join(lines))
            model["model_sha256"] = import_detector_model(
                replacement, gauge_free=True
            ).fingerprint()
    elif attack == "prep":
        body["stim"] = body["stim"].replace("H 0\n", "H 1\n", 1)
    elif attack == "stim_boundary":
        body["stim"] = body["stim"].replace("rec[-13]", "rec[-12]", 1)
    elif attack == "extra":
        body["verified"] = True
    elif attack == "skip":
        del body["strict"]["flatten_loops"]
    else:
        packet["schema"] = "other"
    model["text"] = "\n".join(lines)
    with pytest.raises(ValueError, match=reason):
        reader.inspect(_json(_seal(packet)), "steane", "z", 1)


def test_no_site_packages_cli(steane, tmp_path):
    driver = ROOT / "scripts" / "memory_evidence.py"
    path = tmp_path / "input.json"
    command = [
        sys.executable,
        "-I",
        "-B",
        "-S",
        str(driver),
        "inspect",
        "steane",
        "z",
        "1",
        str(path),
    ]
    path.write_bytes(steane)
    result = subprocess.run(command, capture_output=True, cwd=tmp_path, timeout=20)
    assert result.returncode == 0 and json.loads(result.stdout)["graph"]["joint_outputs"] == 1024
    path.write_bytes(steane[:-1])
    invalid = subprocess.run(command, capture_output=True, cwd=tmp_path, timeout=20)
    assert invalid.returncode == 1 and not invalid.stdout
    assert json.loads(invalid.stderr)["status"] == "rejected"


def test_reference_substitution_and_binding(reader, steane):
    packet = json.loads(steane)
    ref = packet["body"]["reference"]
    # A stabilizer shift preserves these parities but is not the recorded Stim convention.
    for site in [0, 2, 4, 6]:
        ref["measurements"][6 + site] = 1
    with pytest.raises(ValueError, match="digest"):
        reader.inspect(_json(packet), "steane", "z", 1)
    with pytest.raises(ValueError, match="raw Stim reference"):
        reader.inspect(_json(_seal(packet)), "steane", "z", 1)
    with pytest.raises(ValueError, match="request mismatch"):
        reader.inspect(steane, "steane", "x", 1)


def test_cannot_bypass_refusal(producer, reader):
    wire = producer.produce("target", "z", 5)
    packet = json.loads(wire)
    packet["body"]["model"] = {"status": "compiled", "events": []}
    with pytest.raises(ValueError, match="expected DEM refusal"):
        reader.inspect(_json(_seal(packet)), "target", "z", 5)


def test_identify_logical_only_columns(reader):
    # A graph-level probe only, without claiming a physical origin for either error.
    events = import_module("memory_checks.events")
    data = dict(
        schema="qeclang.detector_model.v1",
        checks=dict(ncols=2, rows=[[0]]),
        observables=dict(ncols=2, rows=[[1]]),
        probabilities=[0.125, 0.25],
    )
    model = dict(
        text="error(0.125) D0\nerror(0.25) L0", model_sha256=sha256(_json(data)).hexdigest()
    )
    index, _, graph = events._columns(model, 1, 1, 2)
    assert index == {1: 0, 2: 1} and graph["logical_only"] == 1


def _cli(root, *args, no_site=False):
    flags = ["-I", "-B"]
    if no_site:
        flags.append("-S")
    return subprocess.run(
        [sys.executable, *flags, "scripts/memory_evidence.py", *args],
        cwd=root,
        capture_output=True,
        timeout=30,
    )


def _rejected(result, category, exit_code=1):
    assert result.returncode == exit_code and result.stdout == b""
    assert 0 < len(result.stderr) <= 128
    assert b"private-token" not in result.stderr
    assert b"/" not in result.stderr and b"\\" not in result.stderr
    message = json.loads(result.stderr)
    assert message["status"] == "rejected" and message["category"] == category
    assert isinstance(message["reason"], str) and message["reason"]


@pytest.fixture
def private_checkout(tmp_path):
    return _checkout(tmp_path)


def _checkout(tmp_path):
    root = tmp_path / "private-token"
    for folder in ("scripts/memory_checks", "scripts/rate_optimum", "src/qeclang"):
        shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT / "scripts/memory_evidence.py", root / "scripts/memory_evidence.py")
    return root


@pytest.mark.parametrize(
    "damage, category",
    [
        ("absent", "input_missing"),
        ("unreadable", "input_denied"),
        ("corrupt", "invalid_input"),
        ("oversize", "input_limit"),
    ],
)
def test_cli_diagnostic_manifest(private_checkout, damage, category):
    rel = Path("examples/constructions/generalized_bicycle_a2.json")
    path = private_checkout / rel
    path.parent.mkdir(parents=True)
    if damage == "unreadable":
        shutil.copyfile(ROOT / rel, path)
        path.chmod(0)
    elif damage == "corrupt":
        path.write_bytes(b'{"private-token":')
    elif damage == "oversize":
        path.write_bytes(b"private-token" * 2000)
    try:
        if damage == "unreadable":
            try:
                path.read_bytes()
            except PermissionError:
                pass
            else:
                pytest.skip("requires enforced read permissions")
        _rejected(_cli(private_checkout, "export", "a2", "x", "1"), category)
    finally:
        if damage == "unreadable":
            path.chmod(0o600)


@pytest.mark.parametrize(
    "damage, category",
    [
        ("absent", "input_missing"),
        ("long", "input_io"),
        ("corrupt", "invalid_input"),
        ("oversize", "input_limit"),
    ],
)
def test_cli_diagnostic_inspect(tmp_path, damage, category):
    path = tmp_path / ("private-token" + ("x" * 20000 if damage == "long" else ""))
    if damage == "corrupt":
        path.write_bytes(b'{"private-token":')
    elif damage == "oversize":
        with path.open("wb") as stream:
            stream.truncate(16_000_001)
    _rejected(_cli(ROOT, "inspect", "steane", "x", "1", path, no_site=True), category)


def test_cli_diagnostic_arguments():
    bad = "private-token" + "x" * 20000
    _rejected(_cli(ROOT, "export", bad, "x", "1"), "invalid_arguments", 2)


def test_cli_diagnostic_missing_dependency():
    _rejected(_cli(ROOT, "export", "steane", "x", "1", no_site=True), "dependency_missing")


@pytest.mark.skipif(sys.platform != "linux", reason="requires the Linux Stim extension")
def test_cli_diagnostic_native_load(private_checkout, steane):
    import stim

    # The driver puts its private scripts directory first, even under -I.
    shadow = private_checkout / "scripts/stim"
    shutil.copytree(
        Path(stim.__file__).parent, shadow, ignore=shutil.ignore_patterns("__pycache__")
    )
    (extension,) = shadow.glob("_detect_machine_architecture*.so")
    args = ("export", "steane", "z", "1")
    control = _cli(private_checkout, *args)
    assert control.returncode == 0 and control.stdout == steane and not control.stderr
    original = extension.read_bytes()
    try:
        extension.write_bytes(b"private-token")
        failed = _cli(private_checkout, *args)
    finally:
        extension.write_bytes(original)
    restored = _cli(private_checkout, *args)
    assert restored.returncode == 0 and restored.stdout == steane and not restored.stderr
    _rejected(failed, "dependency_load_failed")


@pytest.fixture(params=["export", "inspect"])
def delivery(request, steane, tmp_path):
    args = [request.param, "steane", "z", "1"]
    reading = request.param == "inspect"
    if reading:
        packet = tmp_path / "complete.json"
        packet.write_bytes(steane)
        args.append(packet)
    control = _cli(ROOT, *args, no_site=reading)
    assert control.returncode == 0 and not control.stderr
    if reading:
        assert json.loads(control.stdout)["status"] == "checked" and control.stdout.endswith(b"\n")
    else:
        assert control.stdout == steane
    flags = ["-I", "-B"] + (["-S"] if reading else [])
    return [*flags, "scripts/memory_evidence.py", *args], control.stdout


def _output_failure(result):
    assert result.returncode == 1
    assert len(result.stderr) <= 128 and result.stderr.endswith(b"\n")
    assert json.loads(result.stderr) == {
        "status": "rejected",
        "category": "output_io",
        "reason": "output delivery failed",
    }


@pytest.mark.skipif(sys.platform != "linux", reason="requires kernel file size limits")
@pytest.mark.parametrize("flags", [[], ["-u"]], ids=["default", "unbuffered"])
def test_cli_delivery_last_byte(delivery, flags, tmp_path):
    args, expected = delivery
    # Apply the limit only to the child. Its stderr is a separate, writable pipe.
    launch = """
import os, resource, sys
limit = int(sys.argv[1])
resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
os.execv(sys.executable, [sys.executable, *sys.argv[2:]])
"""
    path = tmp_path / "output"
    for limit in (len(expected), len(expected) - 1):
        with path.open("wb") as output:
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-S", "-c", launch, str(limit), *flags, *args],
                cwd=ROOT,
                stdout=output,
                stderr=subprocess.PIPE,
                timeout=30,
            )
        assert path.read_bytes() == expected[:limit]
        if limit == len(expected):
            assert result.returncode == 0 and not result.stderr
        else:
            if "export" in args:
                _rejected(
                    _cli(ROOT, "inspect", "steane", "z", "1", path, no_site=True), "invalid_input"
                )
            else:
                # Losing only LF can leave a parseable verdict. Exit status is essential.
                assert json.loads(path.read_bytes())["status"] == "checked"
            _output_failure(result)


@pytest.mark.skipif(sys.platform != "linux", reason="requires nonblocking pipes")
@pytest.mark.parametrize("flags", [[], ["-u"]], ids=["default", "unbuffered"])
def test_cli_delivery_full_pipe(delivery, flags):
    import fcntl

    args, _ = delivery
    r, w = os.pipe()
    with os.fdopen(r, "rb") as reader:
        with os.fdopen(w, "wb", buffering=0) as writer:
            os.set_blocking(w, False)
            capacity = fcntl.fcntl(w, fcntl.F_GETPIPE_SZ)
            assert writer.write(b"." * capacity) == capacity
            result = subprocess.run(
                [sys.executable, *flags, *args],
                cwd=ROOT,
                stdout=writer,
                stderr=subprocess.PIPE,
                timeout=30,
            )
        assert reader.read() == b"." * capacity
    _output_failure(result)


@pytest.fixture(scope="module")
def private_backend(tmp_path_factory, steane):
    # Cold CLI processes see only these copies under -I -B -S.
    root = _checkout(tmp_path_factory.mktemp("backend"))
    manifest = Path("examples/constructions/cyclic_126_30_10.json")
    (root / manifest).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / manifest, root / manifest)
    for name in ("stim", "numpy"):
        package = Path(import_module(name).__file__).parent
        for path in (package, package.with_name(name + ".libs")):
            if path.is_dir():
                shutil.copytree(
                    path, root / "scripts" / path.name, ignore=shutil.ignore_patterns("__pycache__")
                )
    _backend_control(root, steane)
    return root


def _backend_control(root, steane):
    result = _cli(root, "export", "steane", "z", "1", no_site=True)
    assert result.returncode == 0 and result.stdout == steane and not result.stderr


@pytest.mark.parametrize("package", ["stim", "numpy"])
def test_cli_loading_missing(private_backend, package, steane):
    path = private_backend / "scripts" / package
    moved = path.rename(path.with_name(package + "-absent"))
    try:
        failed = _cli(private_backend, "export", "steane", "z", "1", no_site=True)
    finally:
        moved.rename(path)
    _backend_control(private_backend, steane)
    _rejected(failed, "dependency_missing")


def _backend_probe(root):
    # Exercise admission alone in a fresh process, before any circuit conversion.
    probe = """
import sys
sys.path[:0] = ["scripts", "src"]
from memory_checks.producer import _load_backend
try:
    _load_backend()
except ImportError as exc:
    print(type(exc.__cause__).__name__)
"""
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-c", probe],
        cwd=root,
        capture_output=True,
        timeout=30,
    )


@pytest.mark.skipif(sys.platform != "linux", reason="requires Linux package files and permissions")
@pytest.mark.parametrize("damage", ["denied", "corrupt"])
@pytest.mark.parametrize(
    "filename",
    [
        "numpy/__init__.py",
        "numpy/_core/__init__.py",
        "numpy/version.py",
        pytest.param("numpy/core/multiarray.py", id="late-multiarray"),
        pytest.param("numpy/core/__init__.py", id="late-core"),
        pytest.param("numpy/core/_utils.py", id="late-utils"),
        "stim/__init__.py",
        "stim/_detect_machine_architecture*.so",
    ],
)
def test_cli_loading_failure(private_backend, steane, filename, damage):
    scripts = private_backend / "scripts"
    late = filename.startswith("numpy/core/")
    if late and not (scripts / filename).is_file():
        pytest.skip("NumPy layout lacks this compatibility module")
    if filename == "numpy/_core/__init__.py" and not (scripts / filename).exists():
        filename = "numpy/core/__init__.py"  # NumPy 1.x
    (path,) = scripts.glob(filename)
    mode, data = path.stat().st_mode, path.read_bytes()
    try:
        if damage == "denied":
            path.chmod(0)
            if os.access(path, os.R_OK):
                pytest.skip("requires enforced read permissions")
        else:
            path.write_bytes(b"private-token\x00")
        results = [_cli(private_backend, "export", "steane", "z", "1", no_site=True)]
        if late or filename == "numpy/__init__.py":
            results.append(_cli(private_backend, "export", "target", "z", "5", no_site=True))
        if late:
            probe = _backend_probe(private_backend)
    finally:
        if damage == "denied":
            path.chmod(mode)
        else:
            path.write_bytes(data)
    _backend_control(private_backend, steane)
    for result in results:
        _rejected(result, "dependency_load_failed")
    if late:
        assert probe.returncode == 0 and not probe.stderr
        assert probe.stdout == (b"PermissionError\n" if damage == "denied" else b"SyntaxError\n")
