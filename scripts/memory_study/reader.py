"""Audit fixed-size records from bytes. No simulator, decoder or estimator imports."""

from hashlib import sha256
import json
import math
from random import Random
from statistics import NormalDist

from memory_checks.packet import manifest
from .contract import (
    DESIGN,
    INDEX,
    LABELS,
    ROW,
    SCHEMA,
    STAGES,
    WIDTH,
    bounded,
    design,
    digest,
    parse,
    require,
    wire,
)


def _same(actual, expected):
    require(wire(actual) == wire(expected), "binding")


def _compare(actual, expected):
    if type(expected) is dict:
        require(type(actual) is dict and actual.keys() == expected.keys(), "fields")
        for k, v in expected.items():
            _compare(actual[k], v)
    elif type(expected) is list:
        require(type(actual) is list and len(actual) == len(expected), "length")
        for x, y in zip(actual, expected, strict=True):
            _compare(x, y)
    elif type(expected) is float:
        require(type(actual) is float and abs(actual - expected) <= 2e-10, "statistic")
    else:
        require(type(actual) is type(expected) and actual == expected, "count")


def _interval(x, n, m, old=False):
    """Invert the binomial CDF or the historical KL tail bound without SciPy."""
    tail = 0.05 / (4 * m)

    def lower(k):
        if not k:
            return 0.0
        if k == n:
            return tail ** (1 / n)
        lo, hi = 0.0, k / n
        coefficient = math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
        for _ in range(54):
            p = (lo + hi) / 2
            if old:
                prob = math.exp(k * math.log(p * n / k) + (n - k) * math.log((1 - p) * n / (n - k)))
            else:
                # Start at k, above the mode. Adjacent probabilities decrease.
                term = math.exp(coefficient + k * math.log(p) + (n - k) * math.log1p(-p))
                prob = term
                for i in range(k, n):
                    term *= ((n - i) / (i + 1)) * (p / (1 - p))
                    prob += term
                    if term < 1e-20:
                        break
            if prob <= tail:
                lo = p
            else:
                hi = p
        return lo

    return [lower(x), 1.0 - lower(n - x)]


def effect(a, b, n, m, old=False):
    u, v = _interval(a, n, m, old), _interval(b, n, m, old)
    result = dict(delta=(a - b) / n, interval=[u[0] - v[1], u[1] - v[0]])
    if not old:
        result.update(components=[u, v], m=m)
    return result


def _wilson(x, n, confidence):
    z = NormalDist().inv_cdf((1 + confidence) / 2)
    radius = z * math.sqrt(z * z + 4 * x * (n - x) / n)
    return [
        max(0.0, (2 * x + z * z - radius) / (2 * (n + z * z))),
        min(1.0, (2 * x + z * z + radius) / (2 * (n + z * z))),
    ]


class Tally:
    def __init__(self, k):
        self.counts = dict.fromkeys(LABELS, 0)
        self.errors = [0] * k
        self.weights = [0] * (k + 1)
        self.statuses = {}
        self.iterations = 0

    def add(self, data, label, bits):
        _same([data["label"], data["bits"]], [label, bits])
        self.counts[label] += 1
        for s in data["status"]:
            self.statuses[s] = self.statuses.get(s, 0) + 1
        self.iterations += sum(data["iterations"])
        if bits is not None:
            self.weights[bits.bit_count()] += 1
            for i in range(len(self.errors)):
                self.errors[i] += (bits >> i) & 1

    def result(self, confidence=0.95):
        n = sum(self.counts.values())
        success = self.counts["S"]
        valid = success + self.counts["L"]
        return dict(
            n=n,
            counts=self.counts,
            rates={c: v / n for c, v in self.counts.items()},
            conditional=self.counts["L"] / valid if valid else None,
            failure=(n - success) / n,
            wilson=_wilson(n - success, n, confidence),
            weights=self.weights,
            errors_by_bit=self.errors,
            statuses=self.statuses,
            iterations=self.iterations,
        )


def _dot(rows, word):
    return sum(((word & r).bit_count() % 2) << j for j, r in enumerate(rows))


def _reduce(basis, word):
    while word.bit_length() in basis:
        word ^= basis[word.bit_length()]
    return word


def _basis(rows):
    b = {}
    for word in rows:
        w = _reduce(b, word)
        if w:
            b[w.bit_length()] = w
    return b


def codes_at(directory, plan):
    codes = parse(bounded(directory / "codes.json", INDEX.max_bytes))
    _same({k: digest(wire(v)) for k, v in codes.items()}, plan["inputs"]["codes"])
    for name, c in codes.items():
        hx, hz = c["hx"], c["hz"]
        x, z = c["x"], c["z"]
        n = 2 * len(hx)
        bx, bz = _basis(hx), _basis(hz)
        require(len(x) == len(z) == n - len(bx) - len(bz) == WIDTH[name], "rank")
        require(
            all(_dot(hz, r) == 0 for r in hx + x) and all(_dot(hx, r) == 0 for r in z), "closure"
        )
        require(all(_dot(z, r) == 1 << i for i, r in enumerate(x)), "dual")
        c.update(bx=bx, bz=bz, n=n)
    for field in ("hx", "hz"):
        for a, b in (("bb", "mixed"), ("mixed", "bb")):
            rows = codes[a][field]
            _same(codes[b][field], [w if i % 2 else w ^ rows[i + 1] for i, w in enumerate(rows)])
    for name, h in plan["inputs"]["manifests"].items():
        raw = manifest(name)
        require(digest(raw) == h, "manifest")
        # The fixed literal manifests already use row coordinates.
        construction = json.loads(raw)
        for first, second, sector in (("a", "b", "hx"), ("b", "a", "hz")):
            plus = construction[first]["entries"][0][0]
            minus = construction[second]["entries"][0][0]
            for r, word in enumerate(codes[name][sector]):
                vv = sum(1 << ((r + i) % 63) for (i,) in plus)
                cc = sum(1 << ((r - i) % 63) for (i,) in minus)
                require(word == vv | (cc << 63), "ordered physical rows")
    return codes


def _arm(c, error, arm, fixed):
    x, z = error
    syndrome = [_dot(c["hx"], z), _dot(c["hz"], x)]
    _same(arm["syndrome"], syndrome)
    status, steps, words = arm["status"], arm["iterations"], arm["correction"]
    require(all(type(v) is list and len(v) == 2 for v in (status, steps, words)), "sectors")
    if fixed is not None:
        _same([status, steps, words], [["fixed"] * 2, [0, 0], [fixed, 0]])
    else:
        for s, t, w, d in zip(status, steps, words, reversed(syndrome), strict=True):
            require(type(t) is int and 0 <= t <= 30 and (t == 0) == (d == 0), "iterations")
            require(d != 0 or w == 0, "prior decision")
            require(s == "converged" or (s == "osd0" and t == 30), "full-budget termination")
    require(all(type(w) is int and 0 <= w < 1 << c["n"] for w in words), "correction")
    a, b = x ^ words[0], z ^ words[1]
    if _dot(c["hz"], a) or _dot(c["hx"], b):
        require(fixed is not None, "invalid correction")
        return "I", None
    bits = _dot(c["z"], a) | _dot(c["x"], b)
    logical = bool(_reduce(c["bx"], a) or _reduce(c["bz"], b))
    require(logical == bool(bits), "residual")
    return ("L" if logical else "S"), bits


class Decisions:
    """One deterministic decoder transcript per inspection, including all ancestors."""

    # At most four sector calls per pair and one decision per circuit shot.
    LIMIT = 4 * (11324 + 11256) + 1152 + 20000

    def __init__(self, plan):
        self.inputs = plan["inputs"]
        self.options = plan["options"]
        self.seen = {}

    def _record(self, visible, decision):
        # Fixed-size commitments avoid retaining thousands of long DEM words.
        key = sha256(wire(visible)).digest()
        value = sha256(wire(decision)).digest()
        if key in self.seen:
            require(self.seen[key] == value, "inconsistent deterministic decision")
        else:
            require(len(self.seen) < self.LIMIT, "decision table limit")
            self.seen[key] = value

    def css(self, name, p, arm):
        code = self.inputs["codes"][name]
        options = self.options["bb" if name in ("bb", "mixed") else "gb"]
        # Corrections are X,Z. The corresponding inputs are sz,sx.
        for sector, syndrome in enumerate(reversed(arm["syndrome"])):
            self._record(
                ("css", code, sector, 2 * p / 3, options, syndrome),
                (arm["correction"][sector], arm["iterations"][sector], arm["status"][sector]),
            )

    def circuit(self, key, p, row):
        # Noiseless controls still decode against the 0.001 model (H, L and priors).
        model = self.inputs["circuits"][key]["0.001" if p == "0" else p]["model"]
        self._record(
            ("dem", model, self.options["dem"], row["d"]),
            (row["word"], row["iterations"], row["status"], row["guess"]),
        )


def _pairs(spec, rows, codes, history, decisions=None):
    if decisions is None:
        decisions = Decisions(design())
    rng = Random(spec["seed"])
    names = [spec["left"], spec["right"]]
    a, b = [codes[k] for k in names]
    ctrl = spec["control"]
    fixed = {"zero": 0, "stabilizer": a["hx"][0], "logical": a["x"][0], "wrong_syndrome": 1}.get(
        ctrl
    )
    arms = [Tally(WIDTH[k]) for k in names]
    joint = [[0] * 5 for _ in LABELS]
    cells = [0] * 4
    for row in rows:
        require(row.keys() == {"i", "error", "arms"}, "trial")
        draws = [rng.randrange(1, 4) if rng.random() < spec["p"] else 0 for _ in range(a["n"])]
        error = [sum(1 << i for i, w in enumerate(draws) if w & t) for t in (1, 2)]
        _same(row["error"], error)
        require(type(row["arms"]) is list and len(row["arms"]) == 2, "pair")
        left, right = row["arms"]
        if ctrl == "identity":
            _same(left, right)
        labels = []
        for name, code, data, word, tally in zip(
            names, (a, b), (left, right), (None, fixed), arms, strict=True
        ):
            require(
                data.keys() == {"bits", "label", "syndrome", "correction", "status", "iterations"},
                "arm",
            )
            label, bits = _arm(code, error, data, word)
            if word is None:
                decisions.css(name, spec["p"], data)
            tally.add(data, label, bits)
            labels.append(label)
        if fixed is not None:
            _same(
                labels, ["S", dict(zero="S", stabilizer="S", logical="L", wrong_syndrome="I")[ctrl]]
            )
        joint[LABELS.index(labels[0])][LABELS.index(labels[1])] += 1
        cells[2 * (labels[0] != "S") + (labels[1] != "S")] += 1
    gb = a["n"] == 126
    confidence = 0.9875 if history and gb else 0.95
    m = 4 if gb else 1 if history else 3
    diff = None if ctrl else effect(cells[1], cells[2], spec["n"], m, history)
    return dict(
        arms=[arm.result(confidence) for arm in arms], joint=joint, cells=cells, effect=diff
    )


def read_trials(directory, item, spec):
    h = sha256()
    with (directory / (spec["key"] + ".jsonl")).open("rb") as stream:
        for i in range(spec["n"]):
            line = stream.readline(ROW.max_bytes + 1)
            require(
                len(line) <= ROW.max_bytes and line.endswith(b"\n"), "truncated or oversized trial"
            )
            h.update(line)
            row = parse(line[:-1], ROW)
            require(type(row) is dict and type(row["i"]) is int and row["i"] == i, "trial order")
            yield row
        require(not stream.read(1) and h.hexdigest() == item["sha256"], "trial digest or length")


def _check_seeds(plan):
    """Re-derive each new stream independently of the saved literal table."""
    used = {s["seed"] for s in plan["stages"]["history"]}
    for stage in ("holdout", "pilot", "confirm"):
        for spec in plan["stages"][stage]:
            master = plan["generators"]["ideal" if spec["p"] == "0" else stage]
            for j, batch in enumerate(spec.get("batches", [spec])):
                name = f"{master}|{spec['key']}"
                if stage != "holdout":
                    name += f"|{j}"
                seed = int(sha256(name.encode("ascii")).hexdigest()[:16], 16)
                require(batch["seed"] == seed and seed not in used, "random stream")
                used.add(seed)


def inspect(root, stage, expected):
    plan = design()
    _check_seeds(plan)
    chain = {}
    for name in reversed(STAGES[: STAGES.index(stage) + 1]):
        directory = root / name
        raw = bounded(directory / "index.json", INDEX.max_bytes)
        require(digest(raw) == expected, "index commitment")
        index = parse(raw)
        require(
            index.keys() == {"schema", "design", "stage", "previous", "conditions", "effects"},
            "index",
        )
        _same([index["schema"], index["design"], index["stage"]], [SCHEMA, DESIGN, name])
        expected = index["previous"]
        chain[name] = index
    require(expected is None, "unexpected ancestor")
    result = {}
    decisions = Decisions(plan)
    for name in reversed(chain):
        directory = root / name
        data = chain[name]
        capacity = name in ("history", "holdout")
        if capacity:
            codes = codes_at(directory, plan)
        else:
            if name == "pilot":
                graphs = _graphs(directory, plan)
            totals = {}
        audited = []
        require(
            type(data["conditions"]) is list
            and len(data["conditions"]) == len(plan["stages"][name]),
            "condition count",
        )
        for item, spec in zip(data["conditions"], plan["stages"][name], strict=True):
            require(item.keys() == {"request", "sha256", "batches", "stats"}, "condition")
            _same(item["request"], spec)
            batches = [spec] if capacity else spec["batches"]
            _same(
                item["batches"],
                [dict(requested=s["n"], completed=s["n"], interruption=None) for s in batches],
            )
            require(sum(s["n"] for s in batches) == spec["n"] <= 2000, "budget")
            rows = read_trials(directory, item, spec)
            if capacity:
                stats = _pairs(spec, rows, codes, name == "history", decisions)
            else:
                stats = _shots(spec, rows, graphs, totals, decisions)
            _compare(item["stats"], stats)
            audited.append(dict(key=spec["key"], stats=stats))
        effects = {} if capacity else _differences(totals, name)
        _compare(data["effects"], effects)
        result[name] = dict(conditions=audited, effects=effects)
    return dict(status="checked", design=DESIGN, stages=result)


def _dependencies(rows):
    """Eliminate packed GF(2) rows, carrying their original output coordinates."""
    pivots = {}
    relations = []
    for i, word in enumerate(rows):
        mask = 1 << i
        while word:
            pivot = word.bit_length()
            if pivot not in pivots:
                pivots[pivot] = word, mask
                break
            other, combination = pivots[pivot]
            word ^= other
            mask ^= combination
        else:
            relations.append(mask)
    return tuple(relations)


def _measurement_relations(ir):
    # A relative flip is the same linear map applied to a measurement difference.
    rows = []
    for support in ir["detectors"] + ir["observables"]:
        word = 0
        for measurement in support:
            word ^= 1 << measurement
        rows.append(word)
    return _dependencies(rows)


def _graphs(directory, plan):
    """Recheck C1, then transport its event indices only after verifying every branch."""
    from memory_checks.events import check_events
    from memory_checks.reader import inspect as inspect_memory
    from memory_checks.packet import LIMITS

    graphs = {}
    controls = parse(bounded(directory / "controls.json", ROW.max_bytes), ROW)
    require(controls.keys() == plan["inputs"]["circuits"].keys(), "control grid")
    for key, pin in plan["inputs"]["circuits"].items():
        name, basis = key.split("-")
        raw = bounded(directory / (key + ".json"), LIMITS.max_bytes)
        require(digest(raw) == pin["packet"], "C1 commitment")
        review = inspect_memory(raw, name, basis, 3)
        body = json.loads(raw)["body"]
        require(
            review["source"] == pin["source"]
            and review["logical_frame"] == pin["frame"]
            and digest(wire(body["ir"])) == pin["ir"],
            "frame binding",
        )
        model = body["model"]
        graph = review["graph"]
        reference = []
        for p in ("0.001", "0.0001"):
            expected = pin[p]
            if p == "0.0001":
                text = bounded(directory / (key + ".dem"), 5000000).decode("ascii")
                require(digest(text.encode()) == expected["dem"], "low probability DEM")
                model = dict(model, text=text, model_sha256=expected["model"])
                for op in body["ir"]["operations"]:
                    if op["probability"] is not None:
                        op["probability"] = float(p)
                for entry in body["ir"]["metadata"]["noise"]:
                    entry[1] = float(p)
                graph = check_events(body["ir"], model, 504, 59850)
            require(
                digest(wire(body["ir"])) == expected["ir"]
                and digest(body["stim"].replace("(0.001)", f"({p})").encode()) == expected["stim"]
                and digest(model["text"].encode()) == expected["dem"]
                and model["model_sha256"] == expected["model"],
                "rate binding",
            )
            require(
                (graph["hyperedges"], graph["detector_targets"], graph["mechanisms"])
                == (expected["hyperedges"], expected["edges"], expected["variables"]),
                "graph limits",
            )
            supports = [line.split(" ", 1)[1] for line in model["text"].splitlines()]
            if reference:
                require(reference == supports, "event order")
            reference = supports
        rows = [0] * (441 + WIDTH[name])
        for i, line in enumerate(reference):
            bit = 1 << i
            for token in line.split():
                rows[int(token[1:]) + (441 if token[0] == "L" else 0)] |= bit
        h, logical = rows[:441], rows[441:]
        relations = _measurement_relations(body["ir"])
        # Fixed output order gives the same first independent rows and expansions
        # precisely when the two column spaces agree.
        require(_dependencies(rows) == relations, "event and measurement parity disagree")
        graphs[key] = h, logical, len(reference), relations
        j = next(index for _, branch in model["events"] for index in branch if index >= 0)
        f = 1 << j
        obs = _dot(logical, f)
        _same(
            controls[key],
            [
                dict(
                    d=0,
                    o=1,
                    word="0x0",
                    iterations=[0],
                    status=["converged"],
                    guess=0,
                    label="L",
                    bits=1,
                ),
                dict(
                    d=1,
                    o=0,
                    word="0x0",
                    iterations=[0],
                    status=["converged"],
                    guess=None,
                    label="I",
                    bits=None,
                ),
                dict(
                    d=_dot(h, f),
                    o=obs,
                    word=hex(f),
                    iterations=[1],
                    status=["injected"],
                    guess=obs,
                    label="S",
                    bits=0,
                ),
            ],
        )
    return graphs


def _shot(row, h, logical, n, ideal, relations=None):
    require(
        row.keys() == {"i", "d", "o", "word", "guess", "bits", "iterations", "status", "label"},
        "shot",
    )
    d, o = row["d"], row["o"]
    require(
        type(d) is int and type(o) is int and 0 <= d < 1 << len(h) and 0 <= o < 1 << len(logical),
        "width",
    )
    if relations is None:
        # A standalone check with only the event map still enforces its image.
        relations = _dependencies((*h, *logical))
    require(_dot(relations, d | (o << len(h))) == 0, "measurement parity")
    text = row["word"]
    require(type(text) is str and len(text) <= 2 + (n + 3) // 4, "decision length")
    f = int(text, 16)
    require(0 <= f < 1 << n and hex(f) == text, "decision")
    require(type(row["iterations"]) is list and len(row["iterations"]) == 1, "steps")
    (steps,) = row["iterations"]
    require(type(steps) is int and 0 <= steps <= 30 and (steps == 0) == (d == 0), "iterations")
    if d == 0:
        require(f == 0, "prior decision")
    if ideal:
        require(d == o == 0, "ideal")
    matched = _dot(h, f) == d
    if row["status"] == ["not_converged"]:
        require(not matched and steps == 30 and row["guess"] is None, "refusal")
        return "R", None
    require(row["status"] == ["converged"], "termination")
    if not matched:
        require(row["guess"] is None, "invalid prediction")
        return "I", None
    predicted = _dot(logical, f)
    _same(row["guess"], predicted)
    return ("S" if o == predicted else "L"), predicted ^ o


def _shots(spec, rows, graphs, totals, decisions=None):
    if decisions is None:
        decisions = Decisions(design())
    code, basis, p = spec["code"], spec["basis"], spec["p"]
    key = code + "-" + basis
    h, logical, n, relations = graphs[key]
    tally = Tally(WIDTH[code])
    arm = totals.setdefault((basis, p, code), Tally(WIDTH[code]))
    for row in rows:
        label, bits = _shot(row, h, logical, n, p == "0", relations)
        decisions.circuit(key, p, row)
        tally.add(row, label, bits)
        arm.add(row, label, bits)
    return tally.result()


def _differences(totals, stage):
    output = {}
    for (basis, p, name), target in totals.items():
        if name == "target" and p != "0":
            a, b = target.result(), totals[basis, p, "a2"].result()
            n = a["n"]
            require(b["n"] == n == (128 if stage == "pilot" else 10000), "arm size")
            diff = effect(
                n - a["counts"]["S"], n - b["counts"]["S"], n, 4 if stage == "pilot" else 1
            )
            if stage == "confirm":
                diff["arms"] = {"target": a, "a2": b}
            output[basis + "-" + p] = diff
    return output
