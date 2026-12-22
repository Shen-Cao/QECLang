"""Strict memory circuit runs. Labels stay in the evaluator."""

from collections import Counter
import json
from time import perf_counter


from memory_checks import producer as memory, reader as offline
from memory_checks.events import check_events
from memory_checks.packet import LIMITS, STRICT
from qeclang.circuits import CircuitNoise, css_memory
from qeclang.circuits.stim_backend import compile_detector_model, compile_stim

from .contract import WIDTH, bounded, digest, require, wire
from .minsum import SerialBP
from .producer import _save


def _matrix(rows):
    return tuple(sum(1 << j for j in row) for row in rows)


def _parity(rows, word):
    if not word:
        return 0
    return sum(((r & word).bit_count() & 1) << i for i, r in enumerate(rows))


def _score(checks, logical, d, o, decoded):
    word, steps, status = decoded
    match = _parity(checks, word) == d
    bits = guess = None
    if status == "not_converged":
        require(not match and steps == 30, "inconsistent refusal")
        label = "R"
    elif not match:
        label = "I"
    else:
        guess = _parity(logical, word)
        bits = guess ^ o
        label = "L" if bits else "S"
    return dict(
        d=d,
        o=o,
        word=hex(word),
        guess=guess,
        bits=bits,
        label=label,
        status=[status],
        iterations=[steps],
    )


class Circuits:
    def __init__(self, root, stage, plan):
        self.directory = root / "pilot"
        self.stage = stage
        self.plan = plan
        self.models = {}
        self.failed = Counter()
        self.shots = Counter()
        self.controls = {}
        self.pooled = {"target": [], "a2": []}
        self.costs = {}
        for key, pin in plan["inputs"]["circuits"].items():
            if stage == "confirm" and key.endswith("x"):
                continue
            case, basis = key.split("-")
            start = perf_counter()
            path = self.directory / (key + ".json")
            if stage == "pilot":
                raw = memory.produce(case, basis, 3)
                _save(path, raw)
            else:
                raw = bounded(path, LIMITS.max_bytes)
            require(digest(raw) == pin["packet"], "reference packet")
            offline.inspect(raw, case, basis, 3)
            self.costs[key] = dict(reference=perf_counter() - start)
            body = json.loads(raw)["body"]
            for p in ["0.001", "0.0001"] if stage == "pilot" else ["0.001"]:
                self._prepare(key, p, body, pin[p])
        if stage == "pilot":
            _save(self.directory / "controls.json", wire(self.controls))

    def _prepare(self, key, p, body, pin):
        start = perf_counter()
        case, basis = key.split("-")
        _, code = memory._input(case)
        ir = css_memory(code, basis=basis, rounds=3, noise=CircuitNoise(*([float(p)] * 5)))
        compiled = compile_stim(ir)
        native = compiled.to_stim()
        require(
            ir.fingerprint() == pin["ir"] and digest(compiled.text.encode()) == pin["stim"],
            "circuit",
        )
        conversion = perf_counter()
        artifact = compile_detector_model(compiled)
        model = artifact.model
        require(
            digest(artifact.text.encode()) == pin["dem"]
            and model.fingerprint() == pin["model"]
            and model.checks.nnz == pin["edges"]
            and model.num_faults == pin["variables"],
            "strict graph",
        )
        require(str(native.detector_error_model(**STRICT)) == artifact.text, "strict options")
        if p == "0.0001":
            _save(self.directory / (key + ".dem"), artifact.text.encode())
            graph = check_events(
                memory._ir_data(ir),
                dict(body["model"], text=artifact.text, model_sha256=model.fingerprint()),
                504,
                59850,
            )
            require(graph["hyperedges"] == pin["hyperedges"], "lost responses")
        built = perf_counter()
        decoder = SerialBP(model.checks, model.probabilities, self.plan["options"]["dem"])
        h, logical = (_matrix(m.rows) for m in (model.checks, model.observables))
        self.models[key, p] = native, decoder, h, logical
        self.costs[key][p] = dict(
            circuit=conversion - start, model=built - conversion, bp=perf_counter() - built
        )
        if self.stage == "pilot" and p == "0.001":
            # Isolate a single physical branch, then change only a hidden label.
            index = next(j for _, row in body["model"]["events"] for j in row if j >= 0)
            d, o = _parity(h, 1 << index), _parity(logical, 1 << index)
            zero = decoder.decode(0)
            controls = [
                _score(h, logical, 0, 1, zero),
                _score(h, logical, 1, 0, zero),
                _score(h, logical, d, o, (1 << index, 1, "injected")),
            ]
            require([r["label"] for r in controls] == ["L", "I", "S"], "synthetic controls")
            self.controls[key] = controls

    def run(self, ledger, summary):
        s = ledger.spec
        key = s["code"] + "-" + s["basis"]
        p = s["p"]
        native, decoder, h, logical = self.models[key, p if p != "0" else "0.001"]
        if p == "0":
            native = native.without_noise()
        tested = False
        rows = []
        for batch in s["batches"]:
            start = perf_counter()
            sampler = native.compile_detector_sampler(seed=batch["seed"])
            detectors, truth = sampler.sample(
                batch["n"], separate_observables=True, bit_packed=True
            )
            ledger.timing["sample"] += perf_counter() - start
            for visible, hidden in zip(detectors, truth, strict=True):
                d = int.from_bytes(visible, "little")
                start = perf_counter()
                decision = decoder.decode(d)
                ledger.timing["decode"] += perf_counter() - start
                if self.stage == "pilot" and d and not tested:
                    start = perf_counter()
                    decoder.compare(d, decision)
                    tested = True
                    ledger.timing["reference_bp"] += perf_counter() - start
                o = int.from_bytes(hidden, "little")
                require(o < 1 << len(logical), "observable width")
                row = _score(h, logical, d, o, decision)
                ledger.append(row)
                rows.append(row)
                if p == "0":
                    require(d == o == 0 and row["label"] == "S", "ideal control")
            ledger.batch(batch["n"])
        if p != "0":
            require(self.stage != "pilot" or tested, "missing BP cross-check")
            if self.stage == "confirm":
                self.pooled[s["code"]].extend(rows)
            self.failed[s["basis"], p, s["code"]] += sum(r["label"] != "S" for r in rows)
            self.shots[s["basis"], p, s["code"]] += len(rows)
        return ledger.finish(summary(rows, WIDTH[s["code"]]))

    def comparisons(self):
        result = {}
        for (basis, p, code), n in self.shots.items():
            if code == "target":
                require(self.shots[basis, p, "a2"] == n, "unbalanced")
                result[basis + "-" + p] = (
                    self.failed[basis, p, code],
                    self.failed[basis, p, "a2"],
                    n,
                )
        return result
