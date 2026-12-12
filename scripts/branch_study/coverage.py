"""Compare two branch bounds on fixed BP/OSD0 transcripts without sampling new errors.

The primary analysis conditions on the stored original decisions and stalls.
It verifies their physical effects and repeats every branch solve. Only the
small smoke control also replays the upstream BP and OSD0 computations.
"""
import argparse
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import process_time_ns

from qeclang.decoding import BranchDecoder
from qeclang.decoding.matched_audit import audit_matched_trials
from . import protocol
from .replay import _COUNTERS, _MAX_LINE, _encode, _read, replay


# SHA-256 identities of the four primary transcripts produced at e787f9a.
# A changed transcript and a correspondingly edited campaign cannot pass together.
_FROZEN = {
    "a2-4021031.jsonl": "865cd6d6be0b1e650556a15201a54428ee9cb9f786a30097eb8f1d69d05e4d6e",
    "a2-4021033.jsonl": "31a6613e935b68ba5bea4bfa9c77d1bf6baf93ed8c91a833ea9fd7adeafcbdec",
    "target-4021031.jsonl": "cfb71e83d86a26747bf75f2091c25143f1860eb797623c964a2f9a6cda6db80c",
    "target-4021033.jsonl": "05ea447eb679fa47e5f7a0a3c229b63768dc46bad0eacca9ff8d52e2547e2715",
}
_POLICIES = ("packing", "coverage")
_OPTIONS = {**protocol.OPTIONS, "max_bits": 100_000}
_STATUSES = ("found", "weight_limit", "budget_exhausted")
_SUM = (*_STATUSES, "nodes", "cpu_ns", "ties", "replaced")


def _campaign(path, smoke):
    """Only local settings determine file names, sizes, seeds and decoder policy."""
    mode = "smoke" if smoke else "held_out"
    seeds, trials = (protocol.SMOKE_SEEDS, 8) if smoke else (protocol.SEEDS, 2000)
    jobs = {(case, seed): p for p, seed in zip(protocol.NOISE, seeds, strict=True)
            for case in protocol.CASES}
    digest, rows = sha256(), []
    with Path(path).open("rb") as stream:
        for kind in ("protocol", *("condition" for _ in jobs), "summary"):
            line = stream.readline(65_537)
            if not line or len(line) > 65_536:
                raise ValueError("missing or oversized campaign row")
            row = json.loads(line.decode("ascii"))
            if (type(row) is not dict or row["schema"] != "qeclang.bp_branch_study.v1"
                    or row["mode"] != mode or row["kind"] != kind or type(row["inspect"]) is not bool
                    or (json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode("ascii") != line):
                raise ValueError("invalid branch-study campaign row")
            rows.append(row)
            digest.update(line)
        if stream.read(1):
            raise ValueError("extra branch-study records")
    header, *conditions, summary = rows
    setups = {case: protocol.presentation(*recipe) for case, recipe in protocol.CASES.items()}
    design = dict(noise=protocol.NOISE, seeds=seeds, trials=trials, baseline=protocol.BP_OPTIONS,
                  branch=protocol.OPTIONS, limits=asdict(protocol.LIMITS), confidence=protocol.CONFIDENCE,
                  cases={case: recipe for case, (_, recipe) in setups.items()}, syndrome="perfect",
                  coupling="identical_site_errors", channel="iid_site_depolarizing", sampling="fixed_trials")
    if (summary["valid_campaign"] is not True or any(r["inspect"] != header["inspect"] for r in rows)
            or any(_encode(header[k]) != _encode(v) for k, v in design.items())):
        raise ValueError("incomplete or mismatched branch-study design")
    records = {}
    for record in conditions:
        key = record["case"], record["seed"]
        if key not in jobs or key in records or type(key[1]) is not int or record["p"] != jobs[key]:
            raise ValueError("unexpected or duplicate branch-study condition")
        filename = f"{key[0]}-{key[1]}.jsonl"
        if record["file"] != filename or (not smoke and record["sha256"] != _FROZEN[filename]):
            raise ValueError("unrecognized transcript identity")
        records[key] = record
    return mode, trials, jobs, setups, records, digest.hexdigest()


def _rows(data, trials):
    with BytesIO(data) as stream:
        for _ in range(trials):
            yield _read(stream)[1]
        if stream.read(1):
            raise ValueError("trailing transcript data")


def _admit(path, code, record, p, seed, trials, smoke):
    size = record["bytes"]
    if type(size) is not int or not 0 < size <= trials * _MAX_LINE:
        raise ValueError("invalid transcript size")
    with path.open("rb") as stream:
        data = stream.read(size + 1)
    if len(data) != size or sha256(data).hexdigest() != record["sha256"]:
        raise ValueError("transcript size or digest mismatch")
    options = dict(probability=p, seed=seed, trials=trials, limits=protocol.LIMITS)
    if smoke:
        checked = replay(path, code, **options, bp_options=protocol.BP_OPTIONS, branch_options=protocol.OPTIONS)
        if any(_encode(checked[key]) != _encode(record[key]) for key in checked):
            raise ValueError("smoke replay differs from archived decisions")
    else:
        audit = audit_matched_trials(code, code, (r["trial"] for r in _rows(data, trials)), **options)
        if _encode(audit) != _encode(record["audit"]):
            raise ValueError("physical audit differs from archived trials")
    return data


def _transitions():
    return {status: dict.fromkeys(_STATUSES, 0) for status in _STATUSES}


def _sector_totals(decoders):
    counts = dict(converged=0, osd0=0, iterations=0, transitions=_transitions())
    for name, decoder in decoders.items():
        counts[name] = dict(**dict.fromkeys(_SUM, 0), peak_nodes=0, payload_bits=decoder.payload_bits)
    return counts


def _solve(decoder, syndrome, current, counts):
    start = process_time_ns()
    result = decoder.decode(syndrome)
    counts["cpu_ns"] += process_time_ns() - start
    counts[result.status] += 1
    counts["nodes"] += result.nodes
    counts["peak_nodes"] = max(counts["peak_nodes"], result.nodes)
    chosen = current
    if result.success:
        if (result.weight != result.error.bit_count() or result.weight > decoder.max_weight
                or decoder.checks.matvec(result.error) != syndrome):
            raise ArithmeticError("invalid branch correction")
        if result.weight == current.bit_count():
            counts["ties"] += 1
        if result.weight < current.bit_count():
            counts["replaced"] += 1
            chosen = result.error
    return result, chosen


def _sector(row, sector, decoders, counts, order):
    trial = row["trial"]
    original = trial["source"]
    recorded = row["sectors"][sector]
    current = int(original["validated_correction"][sector], 16)
    selected = dict.fromkeys(_POLICIES, current)
    status, iterations = recorded["baseline"], recorded["iterations"]
    if status not in ("converged", "osd0") or type(iterations) is not int:
        raise ValueError("invalid archived BP status")
    counts[status] += 1
    counts["iterations"] += iterations
    expected = dict(baseline=status, iterations=iterations, replaced=False, search=None)
    if status == "osd0":
        syndrome = int(original["syndrome"]["sz" if sector == "x" else "sx"], 16)
        answers = {}
        for name in order:
            answers[name], selected[name] = _solve(decoders[name], syndrome, current, counts[name])
        old, new = answers["packing"], answers["coverage"]
        if new.nodes > old.nodes or (old.status != "budget_exhausted" and
                (old.status, old.weight, old.error) != (new.status, new.weight, new.error)):
            raise ArithmeticError("coverage changed a completed answer or increased node visits")
        counts["transitions"][old.status][new.status] += 1
        expected["search"] = dict(status=old.status, nodes=old.nodes, weight=old.weight,
                                  error=hex(old.error) if old.success else None)
        expected["replaced"] = selected["packing"] != current
    if (_encode(expected) != _encode(recorded) or
            trial["target"]["validated_correction"][sector] != hex(selected["packing"])):
        raise ValueError("packing solve or selected correction differs from archived trial")
    return selected


def _evaluate(code, data, record, trials):
    decoders = {s: {name: BranchDecoder(checks, bound=name, **_OPTIONS) for name in _POLICIES}
                for s, checks in (("x", code.hz), ("z", code.hx))}
    sectors = {s: _sector_totals(pair) for s, pair in decoders.items()}
    search_count = changed = 0
    outcomes = {name: dict(gained=0, lost=0, failures=0) for name in _POLICIES}
    gained = lost = baseline_failures = 0
    for row in _rows(data, trials):
        trial = row["trial"]
        selected = {}
        for sector in ("x", "z"):
            # Alternate first position across stalls. Only decode calls are timed.
            order = _POLICIES[::-1] if search_count % 2 else _POLICIES
            selected[sector] = _sector(row, sector, decoders[sector], sectors[sector], order)
            search_count += row["sectors"][sector]["baseline"] == "osd0"
        changed += any(pair["packing"] != pair["coverage"] for pair in selected.values())
        initial = trial["source"]["outcome"] == "success"
        baseline_failures += not initial
        x, z = (int(trial["error"][s], 16) for s in ("x", "z"))
        success = {}
        for name, counts in outcomes.items():
            ok = code.hx.contains(x ^ selected["x"][name]) and code.hz.contains(z ^ selected["z"][name])
            success[name] = ok
            counts["failures"] += not ok
            counts["gained"] += ok and not initial
            counts["lost"] += initial and not ok
        if success["packing"] != (trial["target"]["outcome"] == "success"):
            raise ValueError("packing outcome differs from archived trial")
        gained += success["coverage"] and not success["packing"]
        lost += success["packing"] and not success["coverage"]

    transitions = _transitions()
    for sector, counts in sectors.items():
        old = {key: counts.get(key, counts["packing"].get(key)) for key in _COUNTERS}
        if _encode(old) != _encode(record["sectors"][sector]):
            raise ValueError("archived packing totals differ")
        for before, after in transitions.items():
            for status in after:
                after[status] += counts["transitions"][before][status]
    for name, counts in outcomes.items():
        parts = [s[name] for s in sectors.values()]
        counts.update({k: sum(c[k] for c in parts) for k in _SUM})
        counts.update({k: max(c[k] for c in parts) for k in ("peak_nodes", "payload_bits")})
    return dict(sectors=sectors, transitions=transitions, searches=search_count,
                baseline_failures=baseline_failures, packing_failures=outcomes["packing"]["failures"],
                coverage_failures=outcomes["coverage"]["failures"], changed_blocks=changed,
                gained=gained, lost=lost, net_recoveries=gained-lost, **outcomes)


def analyze(campaign, directory, *, smoke=False):
    mode, trials, jobs, setups, records, digest = _campaign(campaign, smoke)
    results = []
    for (case, seed), p in jobs.items():
        record, code = records[case, seed], setups[case][0]
        path = Path(directory) / f"{case}-{seed}.jsonl"
        data = _admit(path, code, record, p, seed, trials, smoke)
        results.append(dict(case=case, p=p, seed=seed, trials=trials, sha256=record["sha256"],
                            stream_sha256=record["audit"]["stream_sha256"],
                            **_evaluate(code, data, record, trials)))
    return dict(schema="qeclang.branch_coverage_study.v1", status="checked", mode=mode,
                campaign_sha256=digest, conditions=results, policies=_POLICIES, options=_OPTIONS,
                scope="exploratory_cached_trials", fresh_samples=False, bp_osd_replayed=smoke,
                timing="alternating_order_process_time_ns_inside_decode",
                difference="coverage_minus_packing_recoveries", **protocol.provenance())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--smoke", action="store_true", help="eight trials per condition with full BP replay")
    args = parser.parse_args(argv)
    try:
        report = analyze(args.campaign, args.directory, smoke=args.smoke)
    except (OSError, TypeError, ValueError, KeyError, ArithmeticError, RecursionError) as exc:
        print(json.dumps({"status": "refused", "reason": str(exc)[:512]}))
        return 2
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
