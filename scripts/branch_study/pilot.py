"""Select a branch radius descriptively on the archived 5% order-63 comparison."""
import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

import benchmark_order63_decoding as study
from inspect_order63_decoding import _canonical, _read
from qeclang.decoding.branch import BranchDecoder
from qeclang.provenance import runtime_provenance


RADII = (6, 7, 8, 9)
MAX_NODES = 1024
P = 0.05


def _load(path, directory, smoke):
    protocol, *conditions, summary = _read(path)
    mode = "smoke" if smoke else "primary"
    seeds = study.SMOKE_SEEDS if smoke else study.PRIMARY_SEEDS
    seed = seeds[study.PROBABILITIES.index(P)]
    count = 8 if smoke else 2000
    source, left = study.presentation(study.SOURCE, 28)
    target, right = study.presentation(study.TARGET, 30)
    design = {"kind": "protocol", "source": left, "target": right, "mode": mode, "seeds": seeds,
              "probabilities": study.PROBABILITIES, "trials_per_probability": count,
              "limits": asdict(study.LIMITS), "bp_options": study.BP_OPTIONS}
    if (any(_canonical(protocol[k]) != _canonical(v) for k, v in design.items()) or
            summary["kind"] != "summary" or summary["mode"] != mode or summary["valid_campaign"] is not True
            or summary["source_stable"] is not True or summary["failed_conditions"]):
        raise ValueError("unexpected or incomplete order-63 campaign")
    row, = (c for c in conditions if c["case"] == "comparison" and c["p"] == P)
    filename = f"comparison-{seed}.jsonl"
    if (row["kind"] != "condition" or row["status"] != "complete" or row["mode"] != mode or
            row["seed"] != seed or row["trials"] != count or row["transcript"]["file"] != filename):
        raise ValueError("unexpected 5% comparison record")
    shots = []
    audit = study.inspect_file(directory/filename, source, target, row, study.LIMITS, observe=shots.append)
    if _canonical(audit) != _canonical(row["audit"]) or len(shots) != count:
        raise ValueError("stored 5% trial audit differs from independent inspection")
    campaign = sha256()
    for record in (protocol, *conditions, summary):
        campaign.update((_canonical(record)+"\n").encode("ascii"))
    metadata = {"mode": mode, "probability": P, "seed": seed, "trials": count, "campaign_sha256": campaign.hexdigest(),
                "transcript_sha256": row["transcript"]["sha256"], "stream_sha256": audit["stream_sha256"],
                "source": audit["source"], "target": audit["target"]}
    return source, target, shots, metadata


def evaluate(code, arm, shots, radius):
    """Only recorded OSD0 sectors trigger a solve. Every tie retains its original correction."""
    searches = {"x": BranchDecoder(code.hz, max_weight=radius, max_nodes=MAX_NODES),
                "z": BranchDecoder(code.hx, max_weight=radius, max_nodes=MAX_NODES)}
    sectors = {s: Counter(found=0, weight_limit=0, budget_exhausted=0, nodes=0, ties=0, replaced=0)
               for s in searches}
    gained = lost = failures = 0
    for shot in shots:
        observed = shot["trial"][arm]
        residual = {}
        for sector, decoder in searches.items():
            current = int(observed["validated_correction"][sector], 16)
            residual[sector] = int(observed["residual"][sector], 16)
            status = shot["decoding"][arm][sector]["status"]
            if status == "converged":
                continue
            if status != "osd0":
                raise ValueError("pilot requires a converged or valid OSD0 baseline")
            syndrome = int(observed["syndrome"]["sz" if sector == "x" else "sx"], 16)
            answer = decoder.decode(syndrome)
            counts = sectors[sector]
            counts[answer.status] += 1
            counts["nodes"] += answer.nodes
            if answer.success:
                if answer.weight == current.bit_count():
                    counts["ties"] += 1
                elif answer.weight < current.bit_count():
                    counts["replaced"] += 1
                    residual[sector] ^= current ^ answer.error
        before = observed["outcome"] == "success"
        after = code.hx.contains(residual["x"]) and code.hz.contains(residual["z"])
        failures += int(not before)
        gained += int(after and not before)
        lost += int(before and not after)
    return {"sectors": sectors, "nodes": sum(row["nodes"] for row in sectors.values()),
            "baseline_failures": failures, "refined_failures": failures-gained+lost,
            "gained": gained, "lost": lost, "net_recoveries": gained-lost}


def pilot(path, directory, *, smoke=False):
    source, target, shots, metadata = _load(path, directory, smoke)
    results = []
    for radius in RADII:
        left, right = evaluate(source, "source", shots, radius), evaluate(target, "target", shots, radius)
        results.append({"max_weight": radius, "source": left, "target": right,
                        "net_recoveries": left["net_recoveries"]+right["net_recoveries"]})
    selected = max(results, key=lambda row: (row["net_recoveries"], -row["max_weight"]))
    return {"schema": "qeclang.order63_branch_pilot.v1", "status": "complete", **metadata,
            "runtime": runtime_provenance(), "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
            "max_nodes_per_osd_sector": MAX_NODES, "selection": "largest_summed_net_then_smallest_radius",
            "radii": results, "selected_max_weight": selected["max_weight"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path, help="order-63 decoding campaign JSONL")
    parser.add_argument("directory", type=Path, help="associated transcript directory")
    parser.add_argument("--smoke", action="store_true", help="use the archived smoke comparison instead")
    args = parser.parse_args(argv)
    try:
        result = pilot(args.campaign, args.directory, smoke=args.smoke)
    except (OSError, ArithmeticError, TypeError, ValueError, KeyError, RecursionError) as error:
        print(_canonical({"status": "refused", "reason": str(error)[:512]}))
        return 2
    print(_canonical(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
