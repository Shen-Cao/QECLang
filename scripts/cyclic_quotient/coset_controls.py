"""Rotation, forced-suffix, work-limit and claim-tampering controls."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace

from benchmark_binomial_distance import require
from cyclic_quotient import physical_oracle as physical
from cyclic_quotient.coset_trial import POLICY, check_attainable, family
from cyclic_quotient.verification import setup
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.analysis.cyclic_quotient.trellis import minimize_cyclic_coset
from qeclang.analysis.cyclic_quotient.trellis.check import check_cyclic_coset_minimum
from qeclang.analysis.cyclic_quotient.trellis.materialize import materialize_cyclic_coset


def rotation(original, shifted):
    order, delta = 12, -8
    sources = []
    for row in (original, shifted):
        _, _, sectors = setup({"nanoseconds": Counter()}, order, row["a"], row["b"], expand=True)
        sources.append(sectors)
    src, dst = sources
    mapping = []
    def move(word):
        return (word % (1 << order)) | (physical.translate(word >> order, delta, order) << order)
    for s in ("x", "z"):
        require({move(w) for w in src[s].own} == set(dst[s].own), "site shift failed an actual generator relation")
        for row in original["classes"]:
            if row["sector"] != s:
                continue
            migrated = move(src[s].canonical_word(row["coordinates"]))
            syndrome, coords = dst[s].decode(migrated)
            other = next(c for c in shifted["classes"] if c["sector"] == s and c["coordinates"] == coords)
            require(syndrome == 0 and row["reader"]["exact"] and other["reader"]["exact"]
                    and row["reader"]["minimum"] == other["reader"]["minimum"], "rotated coset optimum differs")
            mapping.append({"sector": s, "original": row["coordinates"], "translated": coords,
                            "minimum": other["reader"]["minimum"]})
    return {"kind": "control", "case": "rotated_cosets", "order": order, "cc_site_shift": delta,
            "mapping": mapping, "status": "checked"}


def controls():
    order, sector, coords = 31, "z", ["0x1", "0x0"]
    lift, cert, spaces = setup({"nanoseconds": Counter()}, order, *family(order), expand=True)
    space = spaces[sector]

    def optimize(policy, labels=coords):
        return minimize_cyclic_coset(lift, cert, sector=sector, coordinates=labels, limits=policy)

    full = optimize(POLICY)
    base, attained = check_attainable(space, coords, full)
    require(full["status"] == "exact" and attained.bit_count() < base.bit_count(), "improvement control failed")
    for name, policy in (("zero_transitions", replace(POLICY, max_transitions=0)),
                         ("zero_state_visits", replace(POLICY, max_state_visits=0)),
                         ("metric_capacity", replace(POLICY, max_metric_entries=31)),
                         ("no_traceback", replace(POLICY, max_traceback_entries=0))):
        result = optimize(policy)
        check_attainable(space, coords, result)
        verified = check_cyclic_coset_minimum(lift, result, limits=POLICY)
        ok = (result["status"] == "bounded" and verified["status"] == "checked" and verified["attainable"]
              and verified["minimum"] is None and result["upper_bound"] == base.bit_count()
              and result["lower_bound"] == 1 and int(result["boundary_multiplier"], 16) == 0)
        if name == "no_traceback":
            ok = ok and result["usage"]["starts_completed"] > 0 and result["usage"]["traceback_entries"] == 0
        yield {"kind": "control", "case": name, "status": "checked" if ok else "error",
               "report": result, "inspection": verified}
    zero = optimize(replace(POLICY, max_transitions=0, max_traceback_entries=0), ["0x0", "0x0"])
    empty = check_cyclic_coset_minimum(lift, zero, limits=POLICY)
    yield {"kind": "control", "case": "trivial_zero_class", "inspection": empty,
           "status": "checked" if zero["status"] == "exact" and empty["minimum"] == 0 and zero["usage"]["transitions"] == 0 else "error"}
    restricted = check_cyclic_coset_minimum(lift, full, limits=replace(POLICY, max_transitions=0))
    ok = (restricted["status"] == "budget_exhausted" and restricted["attainable"] and restricted["minimum"] is None
          and restricted["lower_bound"] == 1 and restricted["upper_bound"] == attained.bit_count())
    yield {"kind": "control", "case": "independent_replay_quota", "inspection": restricted, "status": "checked" if ok else "error"}

    false_optimum, false_rho, false_geometry = (deepcopy(full) for _ in range(3))
    false_optimum.update(boundary_multiplier="0x0", lower_bound=base.bit_count(), upper_bound=base.bit_count())
    modulus = int(cert["sectors"][sector]["F"], 16)
    false_rho["boundary_multiplier"] = hex(int(full["boundary_multiplier"], 16) ^ modulus)
    require(physical.combine(space.own, int(false_rho["boundary_multiplier"], 16))
            == physical.combine(space.own, int(full["boundary_multiplier"], 16)),
            "suffix-tamper fixture unexpectedly changed the physical stabilizer")
    false_geometry["geometry"]["offsets"][0] = (false_geometry["geometry"]["offsets"][0]+1) % order
    for name, changed in (("attainable_but_false_minimum", false_optimum), ("noncanonical_same_boundary", false_rho),
                          ("wrong_rotation_origin", false_geometry)):
        reject = check_cyclic_coset_minimum(lift, changed, limits=POLICY)
        yield {"kind": "control", "case": name, "inspection": reject,
               "status": "checked" if reject["status"] == "invalid_record" and reject["minimum"] is None else "error"}

    witness = materialize_cyclic_coset(lift, full, limits=POLICY)
    op, dual = (physical.pack(witness[k], 2*order) for k in ("operator", "dual"))
    ok = (witness["status"] == "logical" and op == attained and verify_css_logical(
        space.native, LogicalWitness(sector, op, dual, op.bit_count())))
    yield {"kind": "control", "case": "native_physical_pair", "witness": witness, "status": "checked" if ok else "error"}
