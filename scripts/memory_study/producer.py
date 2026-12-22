"""Fixed-size sampling. Predictions are made from syndromes or detectors only."""

from collections import Counter
from hashlib import sha256
from importlib.metadata import version
from math import isfinite
import platform
from random import Random
from time import perf_counter

from qeclang.analysis.logicals import css_logicals
from qeclang.decoding import CSSBPDecoder, wilson_interval
from qeclang.decoding.paired_stats import paired_failure_statistics
from qeclang.decoding.simulation import _sample_depolarizing_error

from .contract import (
    DESIGN,
    INDEX,
    LABELS,
    ROW,
    SCHEMA,
    WIDTH,
    bounded,
    design,
    digest,
    parse,
    require,
    wire,
)


def _save(path, raw):
    with path.open("xb") as stream:
        if stream.write(raw) != len(raw):
            raise OSError("short write")


class Ledger:
    """Preserve completed prefixes for diagnosis. Only complete files enter the index."""

    def __init__(self, directory, spec):
        self.spec = spec
        self.stream = (directory / (spec["key"] + ".jsonl")).open("xb")
        self.count = 0
        self.hash = sha256()
        self.batches = []
        self.timing = Counter()

    def append(self, row):
        start = perf_counter()
        raw = wire(dict(i=self.count, **row)) + b"\n"
        require(len(raw) <= ROW.max_bytes, "row limit")
        if self.stream.write(raw) != len(raw):
            raise OSError("short write")
        self.hash.update(raw)
        self.count += 1
        self.timing["archive"] += perf_counter() - start

    def batch(self, n):
        self.stream.flush()
        self.batches.append(dict(requested=n, completed=n, interruption=None))

    def finish(self, stats):
        require(self.count == self.spec["n"], "incomplete")
        return dict(
            request=self.spec, sha256=self.hash.hexdigest(), batches=self.batches, stats=stats
        )


def _summary(rows, width, confidence=0.95):
    counts = Counter(row["label"] for row in rows)
    valid = [row["bits"] for row in rows if row["bits"] is not None]
    failures = len(rows) - counts["S"]
    weights = Counter(word.bit_count() for word in valid)
    return dict(
        n=len(rows),
        counts={c: counts[c] for c in LABELS},
        rates={c: counts[c] / len(rows) for c in LABELS},
        failure=failures / len(rows),
        conditional=counts["L"] / len(valid) if valid else None,
        wilson=list(wilson_interval(failures, len(rows), confidence)),
        errors_by_bit=[sum(w >> j & 1 for w in valid) for j in range(width)],
        weights=[weights[j] for j in range(width + 1)],
        statuses=dict(Counter(s for row in rows for s in row["status"])),
        iterations=sum(sum(row["iterations"]) for row in rows),
    )


def _effect(a, b, n, m):
    from scipy.special import betaincinv

    tail = 0.05 / (4 * m)

    def cp(x):
        return [
            float(betaincinv(x, n + 1 - x, tail)) if x else 0.0,
            float(betaincinv(x + 1, n - x, 1 - tail)) if x < n else 1.0,
        ]

    left, right = cp(a), cp(b)
    return dict(
        delta=(a - b) / n,
        interval=[left[0] - right[1], left[1] - right[0]],
        components=[left, right],
        m=m,
    )


def _codes():
    from benchmark_order63_decoding import SOURCE, TARGET, presentation
    from benchmark_paired_decoding import build_published_bb, presentation_pair

    bb = build_published_bb("bb_72").lower()
    return dict(
        bb=bb,
        mixed=presentation_pair(bb, mix=True)[0],
        a2=presentation(SOURCE, 28)[0],
        target=presentation(TARGET, 30)[0],
    )


def _capacity(ledger, plan, stage, codes, frames):
    spec = ledger.spec
    p = spec["p"]
    names = spec["left"], spec["right"]
    options = plan["options"]["bb" if names[0] in ("bb", "mixed") else "gb"]
    control = spec["control"]
    fixed = {
        "zero": 0,
        "logical": frames["bb"].x[0],
        "stabilizer": codes["bb"].hx.rows[0],
        "wrong_syndrome": 1,
    }
    start = perf_counter()
    decoders = [CSSBPDecoder(codes[name], 2 * p / 3, 2 * p / 3, **options) for name in names]
    ledger.timing["prepare"] += perf_counter() - start
    rng = Random(spec["seed"])
    n = spec["n"]
    pairs = []
    for _ in range(n):
        start = perf_counter()
        x, z = _sample_depolarizing_error(rng, codes[names[0]].n, p)
        ledger.timing["sample"] += perf_counter() - start
        pair = []
        for arm, (name, decoder) in enumerate(zip(names, decoders, strict=True)):
            code, frame = codes[name], frames[name]
            sx, sz = code.hx.matvec(z), code.hz.matvec(x)
            start = perf_counter()
            if arm and control in fixed:
                answer = [fixed[control], 0]
                status, iterations = ["fixed", "fixed"], [0, 0]
            else:
                result = decoder.decode(sx, sz)
                answer = [result.x.error, result.z.error]
                status = [result.x.status, result.z.status]
                iterations = [result.x.iterations, result.z.iterations]
            ledger.timing["decode"] += perf_counter() - start
            cx, cz = answer
            bits = None
            if None in answer:
                label = "R"
            elif (code.hx.matvec(cz), code.hz.matvec(cx)) != (sx, sz):
                label = "I"
            else:
                bits = sum(
                    1 << j
                    for j, (lx, lz) in enumerate(zip(frame.x, frame.z, strict=True))
                    if ((lx & (z ^ cz)).bit_count() | (lz & (x ^ cx)).bit_count()) & 1
                )
                label = "L" if bits else "S"
            pair.append(
                dict(
                    syndrome=[sx, sz],
                    correction=answer,
                    status=status,
                    iterations=iterations,
                    label=label,
                    bits=bits,
                )
            )
        ledger.append(dict(error=[x, z], arms=pair))
        if control == "identity":
            require(pair[0] == pair[1], "identity")
        if control in fixed:
            require(
                pair[0]["label"] == "S"
                and pair[1]["label"]
                == dict(zero="S", logical="L", stabilizer="S", wrong_syndrome="I")[control],
                "control",
            )
        pairs.append(pair)
    ledger.batch(n)
    joint = Counter((a["label"], b["label"]) for a, b in pairs)
    cells = [
        sum(k for (a, b), k in joint.items() if 2 * (a != "S") + (b != "S") == j) for j in range(4)
    ]
    historical = stage == "history"
    confidence = 0.9875 if historical and names[0] in ("a2", "target") else 0.95
    arms = [
        _summary(list(rows), WIDTH[name], confidence)
        for name, rows in zip(names, zip(*pairs), strict=True)
    ]
    effect = None
    if control is None:
        if historical:
            stats = paired_failure_statistics(*cells, confidence=confidence)
            effect = dict(
                delta=stats["difference_target_minus_source"], interval=stats["difference_interval"]
            )
        else:
            effect = _effect(cells[1], cells[2], n, 3 if names[0] == "bb" else 4)
    return ledger.finish(
        dict(
            arms=arms,
            joint=[[joint[a, b] for b in LABELS] for a in LABELS],
            cells=cells,
            effect=effect,
        )
    )


def _confirmation_budget(root, plan):
    """Local scheduling gate. Timing logs are not part of the statistical verdict."""
    raw = bounded(root / "pilot" / "timing.jsonl", INDEX.max_bytes)
    pilot = plan["stages"]["pilot"]
    require(raw.endswith(b"\n") and raw.count(b"\n") == len(pilot) + 2, "incomplete pilot log")

    def positive(value):
        return type(value) in (int, float) and isfinite(value) and value > 0

    estimates = []
    previous = 0
    for i, line in enumerate(raw[:-1].split(b"\n")):
        row = parse(line, ROW)
        event = "prepared" if i == 0 else "archived" if i == len(pilot) + 1 else "complete"
        fields = {"event", "elapsed"}
        if event == "complete":
            fields.update(("key", "seconds", "timing"))
        require(
            type(row) is dict and row.keys() == fields and row["event"] == event, "pilot log event"
        )
        require(positive(row["elapsed"]) and row["elapsed"] > previous, "pilot elapsed time")
        previous = row["elapsed"]
        if event != "complete":
            continue
        spec = pilot[i - 1]
        require(row["key"] == spec["key"] and positive(row["seconds"]), "pilot condition")
        timing = row["timing"]
        keys = {"decode", "archive", "sample"}
        if spec["p"] != "0":
            keys.add("reference_bp")
        require(
            type(timing) is dict and timing.keys() == keys and all(map(positive, timing.values())),
            "pilot timing",
        )
        if spec["basis"] == "z" and spec["p"] == "0.001":
            estimates.append(timing["decode"] / spec["n"])
    n = sum(s["n"] for s in plan["stages"]["confirm"])
    require(
        len(estimates) == 2 and 1.5 * n * max(estimates) <= plan["limits"]["confirm_seconds"],
        "confirmation budget",
    )


def produce(root, stage, previous):
    plan = design()
    require(
        platform.python_version() == plan["versions"]["python"]
        and all(version(k) == v for k, v in plan["versions"].items() if k != "python"),
        "version",
    )
    if stage == "confirm":
        _confirmation_budget(root, plan)
    start = perf_counter()
    directory = root / stage
    directory.mkdir(parents=True, exist_ok=False)
    index = dict(
        schema=SCHEMA, design=DESIGN, stage=stage, previous=previous, conditions=[], effects={}
    )
    capacity = stage in ("history", "holdout")
    if capacity:
        codes = _codes()
        frames = {
            k: css_logicals(codes["bb"] if k == "mixed" else code) for k, code in codes.items()
        }
        raw = {
            k: dict(hx=code.hx.rows, hz=code.hz.rows, x=frames[k].x, z=frames[k].z)
            for k, code in codes.items()
        }
        require(
            {k: digest(wire(v)) for k, v in raw.items()} == plan["inputs"]["codes"], "ordered input"
        )
        _save(directory / "codes.json", wire(raw))
    else:
        from .circuit import Circuits

        circuits = Circuits(root, stage, plan)
        _save(directory / "preparation.json", wire(circuits.costs))
    with (directory / "timing.jsonl").open("xb") as log:

        def report(**values):
            log.write(wire(dict(elapsed=perf_counter() - start, **values)) + b"\n")
            log.flush()

        report(event="prepared")
        for spec in plan["stages"][stage]:
            ledger = Ledger(directory, spec)
            begin = perf_counter()
            try:
                with ledger.stream:
                    if capacity:
                        item = _capacity(ledger, plan, stage, codes, frames)
                    else:
                        item = circuits.run(ledger, _summary)
                    index["conditions"].append(item)
            except BaseException:
                report(
                    event="interrupted",
                    key=spec["key"],
                    requested=spec["n"],
                    completed=ledger.count,
                )
                raise
            report(
                event="complete",
                key=spec["key"],
                seconds=perf_counter() - begin,
                timing=ledger.timing,
            )
        if not capacity:
            for key, (a, b, n) in circuits.comparisons().items():
                index["effects"][key] = _effect(a, b, n, 4 if stage == "pilot" else 1)
                if stage == "confirm":
                    index["effects"][key]["arms"] = {
                        c: _summary(rows, WIDTH[c]) for c, rows in circuits.pooled.items()
                    }
        data = wire(index)
        require(len(data) <= INDEX.max_bytes, "index limit")
        _save(directory / "index.json", data)
        report(event="archived")
    return digest(data)
