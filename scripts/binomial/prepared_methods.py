"""Time matched residual producers and their independent readers, including setup."""
from collections import Counter
from hashlib import sha256
from time import perf_counter_ns

from benchmark_binomial_distance import require
from qeclang.analysis.binomial_residual import BinomialResidualLimits, classify_binomial_residual, prepare_binomial_residual
from qeclang.analysis.binomial_residual.batch import ResidualBatchLimits, run_residual_batch
from qeclang.analysis.binomial_residual.batch_check import check_residual_batch
from qeclang.analysis.binomial_residual.check import check_binomial_residual
from qeclang.analysis.binomial_residual.prepared_check import prepare_binomial_residual_reader
from qeclang.constructions.records import canonical_json, to_dict

FACTS = ("weight", "classification", "syndrome", "logical_components")
ANALYSIS = BinomialResidualLimits(max_integer_bits=4096, max_factors=16, max_steps=100_000,
                                 max_input_sites=100_000, max_coordinate_steps=2_000_000)
BATCH = ResidualBatchLimits(max_declared_jobs=4096, max_declared_sites=1_000_000, max_cases=4096, analysis=ANALYSIS)


def facts(row):
    return {k: row[k] for k in FACTS}


def nbytes(value):
    return len(canonical_json(value).encode("ascii"))


def measure(mode, data, workload, expected):
    lift, certificate, jobs = data["lift"], data["proof"], workload["jobs"]
    times = {}

    def phase(name, fn):
        start = perf_counter_ns()
        result = fn()
        times[name] = perf_counter_ns() - start
        return result

    def check_raw(job, row):
        if (row["error"] != job["error"] or row["correction"] != job["correction"]
                or row["distance_certificate"] != certificate):
            raise ValueError("one-shot receipt differs from the externally supplied job or certificate")
        return check_binomial_residual(lift, row, limits=ANALYSIS)

    prep_p, prep_r = Counter(), Counter()
    if mode == "one_shot":
        rows = phase("produce", lambda: [classify_binomial_residual(lift, certificate, j["error"],
                           correction=j["correction"], limits=ANALYSIS) for j in jobs])
        reads = phase("inspect", lambda: [check_raw(j, r) for j, r in zip(jobs, rows, strict=True)])
        output = rows
    elif mode == "prepared":
        p = phase("producer_setup", lambda: prepare_binomial_residual(lift, certificate, limits=ANALYSIS))
        require(p.status == "prepared", f"producer preparation: {p.reason}")
        prep_p.update(p.usage)
        rows = phase("produce", lambda: [p.context.classify(j["error"], correction=j["correction"], limits=ANALYSIS)
                                         for j in jobs])
        reader = phase("reader_setup", lambda: prepare_binomial_residual_reader(lift, certificate, limits=ANALYSIS))
        require(reader.status == "prepared", f"reader preparation: {reader.reason}")
        prep_r.update(reader.usage)
        reads = phase("inspect", lambda: [reader.context.check(j["error"], facts(r), correction=j["correction"],
                                            limits=ANALYSIS) for j, r in zip(jobs, rows, strict=True)])
        output = rows
    elif mode == "batch":
        output = phase("produce", lambda: run_residual_batch(lift, certificate, workload, limits=BATCH))
        require(output["status"] == "complete", f"batch producer: {output['reason']}")
        check = phase("inspect", lambda: check_residual_batch(lift, workload, output, limits=BATCH))
        require(check["status"] == "checked" and check["verified_count"] == len(jobs),
                "independent batch reader did not check the complete workload")
        rows = output["rows"]
        for i, row in enumerate(rows):
            require(row["ordinal"] == i, "batch job position changed")
        require(output["basis"] == expected[0]["basis"] and output["source"] == certificate["source"]
                and output["distance_certificate"] == certificate, "batch setup source or period basis differs")
        pu, ru = output["usage"], check["usage"]
        prep_p.update(output["preparation_usage"])
        prep_r.update(check["preparation_usage"])
    else:
        raise ValueError("unknown measurement method")
    if mode != "batch":
        pu, ru = prep_p.copy(), prep_r.copy()
        for p, r, truth in zip(rows, reads, expected, strict=True):
            require(p["status"] == r["status"] == "checked" and p["basis"] == r["basis"] == truth["basis"]
                    and p["source"] == r["source"] == certificate["source"] and facts(r) == facts(truth),
                    "per-job independent verification returned different facts")
            pu.update(p["usage"])
            ru.update(r["usage"])
    answers = [facts(r) for r in rows]
    require(answers == [facts(r) for r in expected], "classification differs from the physical or analytic oracle")
    timing = {**times, "producer_including_setup": times["produce"] + times.get("producer_setup", 0),
              "reader_including_setup": times["inspect"] + times.get("reader_setup", 0),
              "total": sum(times.values())}
    sizes = {"manifest": nbytes(to_dict(lift)), "distance_certificate": nbytes(certificate),
             "external_workload": nbytes(workload), "producer_output": nbytes(output)}
    return {"mode": mode, "nanoseconds": timing, "wire_bytes": sizes,
            "producer_usage": dict(pu), "reader_usage": dict(ru),
            "producer_preparation_usage": dict(prep_p) if mode != "one_shot" else None,
            "reader_preparation_usage": dict(prep_r) if mode != "one_shot" else None,
            "fact_digest": sha256(canonical_json(answers).encode("ascii")).hexdigest()}, output if mode == "batch" else None
