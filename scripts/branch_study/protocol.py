"""Fixed pilot-independent streams and verification of each decoder comparison."""
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from benchmark_order63_decoding import BP_OPTIONS, LIMITS, SOURCE, TARGET, presentation
from qeclang.decoding import CSSBPBranchDecoder
from qeclang.provenance import runtime_provenance
from .comparison import compare
from .production import produce
from .replay import replay


ROOT = Path(__file__).resolve().parents[2]
CASES = {"a2": (SOURCE, 28), "target": (TARGET, 30)}
NOISE = (.05, .07)
SEEDS = (4021031, 4021033)
SMOKE_SEEDS = (4021049, 4021051)
CONFIDENCE = .994
OPTIONS = dict(max_weight=9, max_nodes=1024, max_bits=19726,
               max_variables=126, max_checks=63, max_edges=630)


def provenance():
    paths = [ROOT/SOURCE, ROOT/TARGET, ROOT/"scripts/benchmark_order63_decoding.py",
             ROOT/"scripts/order63_decoding/transcript.py"]
    paths.extend(sorted(Path(__file__).resolve().parent.glob("*.py")))
    return {"runtime": runtime_provenance(),
            "sources": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}}


def _control(code):
    """Require the pilot failure to be rescued only when the search admits it."""
    p = 2*.05/3

    def recover(nodes):
        options = {**BP_OPTIONS, **OPTIONS, "max_nodes": nodes}
        decoder = CSSBPBranchDecoder(code, p, p, **options)
        return decoder.decode(0x12047144800a0ae8, 0x1018d001004000)

    limited, full = recover(0), recover(OPTIONS["max_nodes"])
    if (limited.z.search.status != "budget_exhausted" or limited.z.replaced
            or limited.z.error != 0x124401c000081800008338100011d88
            or limited.z.baseline != full.z.baseline or full.x.search is not None
            or full.x.error != 0x800000000000000008000000000
            or not full.z.replaced or full.z.error != 0x500480000000000000000c000000000):
        raise ArithmeticError("six-site control did not reproduce both budget outcomes")
    return {"zero_budget": limited.z.search.status, "original_z_weight": limited.z.error.bit_count(),
            "refined_z_weight": full.z.error.bit_count(), "search_nodes": full.z.search.nodes}


def design(smoke):
    trials, seeds = (8, SMOKE_SEEDS) if smoke else (2000, SEEDS)
    a2, left = presentation(*CASES["a2"])
    target, right = presentation(*CASES["target"])
    if a2.n != target.n or a2.n != LIMITS.max_qubits:
        raise ValueError("the two ordered blocks must match the study width")
    return {"noise": NOISE, "seeds": seeds, "trials": trials, "cases": {"a2": left, "target": right},
            "baseline": BP_OPTIONS, "branch": OPTIONS, "limits": asdict(LIMITS),
            "channel": "iid_site_depolarizing", "component_prior": "2*p/3", "syndrome": "perfect",
            "sampling": "fixed_trials", "coupling": "identical_site_errors",
            "effect_units": "block_failure_probability",
            "refinement_direction": "refined_minus_original", "codes_direction": "target_minus_a2",
            "selection": {"pilot_seed": 2097611, "pilot_probability": .05, "pilot_trials": 2000,
                          "candidate_radii": [6, 7, 8, 9], "max_nodes": 1024},
            "control": _control(target), "confidence": CONFIDENCE, "effect_count": 8,
            "simultaneous_confidence_floor": .95}


def condition(directory, case, p, seed, trials, inspect):
    path = directory / f"{case}-{seed}.jsonl"
    code, recipe = presentation(*CASES[case])
    options = dict(probability=p, seed=seed, trials=trials, limits=LIMITS,
                   bp_options=BP_OPTIONS, branch_options=OPTIONS)
    start = perf_counter_ns()
    observation = None if inspect else produce(path, code, confidence=CONFIDENCE, **options)
    middle = perf_counter_ns()
    checked = replay(path, code, **options)
    elapsed = perf_counter_ns() - middle
    audit = checked["audit"]
    if (audit["status"] != "checked" or audit["source"] != recipe["presentation"]
            or audit["target"] != recipe["presentation"]):
        raise ArithmeticError("audit reported a different presentation")
    if observation is not None:
        if any(observation[k] != checked[k] for k in ("sha256", "bytes")):
            raise ArithmeticError("saved transcript differs from the observed bytes")
        result = observation["result"]
        for key in ("stream_sha256", "trials", "seed", "outcomes", "arm_outcomes", "first_discordance"):
            if result[key] != audit[key]:
                raise ArithmeticError(f"physical replay mismatch on {key}")
    return {"case": case, "p": p, "seed": seed, "file": path.name, **checked,
            "replay_ns": elapsed, "production_ns": None if inspect else middle-start,
            "cost": None if inspect else observation["cost"],
            "statistics": None if inspect else observation["result"]["statistics"]}


def effects(directory, records, p, seed, trials):
    a, b = (records[(case, seed)] for case in CASES)
    if a["audit"]["stream_sha256"] != b["audit"]["stream_sha256"]:
        raise ArithmeticError("physical streams differ between codes")
    stats = compare(directory/a["file"], directory/b["file"], a2_digest=a["sha256"],
                    target_digest=b["sha256"], trials=trials, confidence=CONFIDENCE)
    if set(stats) != {"a2_refinement", "target_refinement", "original_codes", "refined_codes"}:
        raise ArithmeticError("incomplete effect family")
    for row in (a, b):
        if row["statistics"] is not None and stats[row["case"]+"_refinement"] != row["statistics"]:
            raise ArithmeticError("trial-level and simulation statistics disagree")
    return {"p": p, "seed": seed, "stream_sha256": a["audit"]["stream_sha256"], "effects": stats}
