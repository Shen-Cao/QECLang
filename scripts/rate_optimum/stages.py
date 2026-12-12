"""Run each unresolved divisor representative once and retain its standalone proof."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json

from benchmark_binomial_distance import require
from cyclic_quotient.verification import timed
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.records import canonical_json, digest
from qeclang.experiments.domain_coverage import CoverageLimits, check_domain_coverage, evaluate_domain_coverage
from qeclang.experiments.rate_screen import RateScreenLimits, check_rate_screen, screen_cyclic_rate


SCREEN = RateScreenLimits()


def coverage_limits():
    base = CoverageLimits()
    cover = replace(base.cover, max_members=25_000, max_groups=512,
                    affine=replace(base.cover.affine, max_steps=100_000_000))
    inspection = replace(base.reader.inspection, max_certificates=4096, max_relation_checks=4096,
                         max_exclusion_verify_steps=200_000_000, max_lift_comparison_units=5_000_000)
    reader = replace(base.reader, cover=cover, inspection=inspection, max_evaluations=512)
    portfolio = replace(base.portfolio, max_steps=4_000_000, physical=replace(base.portfolio.physical, regions=8))
    return replace(base, cover=cover, reader=reader, max_evaluations=512, max_total_steps=80_000_000, portfolio=portfolio)


COVERAGE = coverage_limits()


def save(path, record):
    wire = canonical_json(record).encode("ascii")
    with path.open("xb") as stream:
        stream.write(wire)
    payload = path.read_bytes()
    require(payload == wire, "archived bytes differ from the produced record")
    return {"file": path.name, "bytes": len(wire), "sha256": sha256(wire).hexdigest()}, json.loads(payload)


def screen(directory, spec, target):
    row = {"kind": "screen", "nanoseconds": Counter()}
    result = timed(row, "production", screen_cyclic_rate, spec, target=target, limits=SCREEN)
    row["artifact"], data = save(directory / "screen.json", result)
    check = timed(row, "inspection", check_rate_screen, spec, data, target=target, limits=SCREEN)
    require(check["status"] == "checked" and check["verdict"] == "unresolved", "expected unresolved domains")
    row.update({k: check[k] for k in ("upper_bound", "positive_pairs", "positive_anchored_pairs",
                                      "remaining_pairs", "remaining_anchored_pairs", "groups")})
    row.update(producer_usage=result["usage"], reader_usage=check["usage"], status="checked")
    return row, data


def evaluate(directory, number, group):
    spec = CyclicDivisorSpec.from_dict(group["representative"])
    row = {"kind": "coverage", "group": number, "spec": spec.to_dict(), "unit_images": len(group["maps"]),
           "nanoseconds": Counter()}
    result = timed(row, "evaluation", evaluate_domain_coverage, spec, limits=COVERAGE)
    row["artifact"], data = save(directory / f"coverage-{hex(spec.divisor)}.json", result)
    check = timed(row, "inspection", check_domain_coverage, spec, data, limits=COVERAGE.reader)
    require(check["status"] == "checked" and check["result_status"] == "optimal" and check["complete"]
            and check["exact_members"] == check["size"], "an unresolved group lacks complete exact coverage")
    row.update({key: check[key] for key in ("size", "group_count", "evaluated_groups", "histogram",
                                           "maximum", "best_index", "best_source", "reader_usage")})
    row.update(status="checked", production_steps=data["production_steps"], cover_usage=data["cover"]["usage"])
    return row, data


def selected_member(evidence, proof):
    group = evidence[proof["best_group"]]
    index = proof["best_index"]
    anchor, = (item for item in group["cover"]["groups"] if item["maps"][0][0] == index)
    assessment, = (item["receipt"] for item in group["assessments"] if item["index"] == index)
    construction = anchor["construction"]
    require(digest(construction) == proof["best_source"] == assessment["source"] and
            assessment["distance"] == proof["maximum"], "selected source or attained distance differs")
    return construction, {k: assessment[k] for k in ("n", "k", "distance", "source")}


def totals(rows):
    """Sum only the coverage calls. Screen and global composition are metered separately."""
    sums, cover, workflow, reads = Counter(), Counter(), Counter(), Counter()
    for row in rows:
        sums.update({k: row[k] for k in ("size", "group_count", "evaluated_groups", "production_steps")})
        sums.update(receipt_bytes=row["artifact"]["bytes"])
        cover.update(row["cover_usage"])
        workflow.update(row["reader_usage"]["workflow"])
        reads.update(row["reader_usage"]["cover"])
        reads.update(bound_steps=row["reader_usage"]["bound_steps"])
    return {"coverage": sums, "cover_production": cover, "cover_and_bound_inspection": reads,
            "workflow_inspection": workflow}
