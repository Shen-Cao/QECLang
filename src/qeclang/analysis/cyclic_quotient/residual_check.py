"""Independent reconstruction of cyclic CSS residual classes on the original physical sites."""
from dataclasses import asdict

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_mul
from .chart import admit_chart
from .model import CyclicQuotientLimits, UnsupportedChart
from .physical import (SECTORS, admitted_paulis, canonical_coordinate, coordinate_pair, expanded_boundary,
                       keys, metadata, refusal, require, row_offsets, syndrome_rows, weight)
from .words import cyclic_mul


_FACTS = ("weight", "syndrome", "classification", "coordinates", "stabilizer_multipliers")
_FIELDS = ("schema", "status", "reason", "source", "chart_certificate", "error", "correction", "steps", "limits", *_FACTS)


def _reconstruct(chart, sector, pair, rho_word, offsets, blocks, budget):
    data = chart.sectors[sector]
    first, second = coordinate_pair(pair, data, chart.order)
    rho = canonical_coordinate(rho_word, data.F, chart.order)
    verify_reconstruction(chart, sector, (first, second), rho, offsets, blocks, budget)
    return [hex(first), hex(second)], hex(rho)


def verify_reconstruction(chart, sector, coordinates, rho, offsets, blocks, budget):
    """Check the physical reconstruction identity for admitted residues and multiplier."""
    data = chart.sectors[sector]
    first, second = coordinates
    # Columns of U are (alpha,beta) and (t',s'); F*first has degree < L.
    lifted = poly_mul(data.F, first, budget=budget)
    rep_u = cyclic_mul(data.alpha, lifted, chart.modulus, budget) ^ cyclic_mul(
        data.t_prime, second, chart.modulus, budget)
    rep_v = cyclic_mul(data.beta, lifted, chart.modulus, budget) ^ cyclic_mul(
        data.s_prime, second, chart.modulus, budget)
    du, dv = expanded_boundary(rho, offsets[sector], chart.order, budget)
    require((rep_u ^ du, rep_v ^ dv) == blocks, "declared coordinates and original generator rows do not reconstruct the residual")


def check_cyclic_residual(lift, receipt, *, limits=CyclicQuotientLimits()):
    """Verify Pauli inputs, literal syndromes, and the two supplied reconstruction identities.

    The reader checks the exact ordered cyclic lift. It compares each closed
    sector with its representative plus the reported combination of physical
    check rows. It uses no coordinate-extraction division, gcd search or rank
    solver. The caller supplies all admission and verification limits.
    """
    if not isinstance(limits, CyclicQuotientLimits):
        raise TypeError("expected CyclicQuotientLimits")
    budget = ArithmeticBudget(limits.max_steps)
    out = dict(schema="qeclang.cyclic_quotient_residual_inspection.v1", status="invalid_record",
               reason=None, source=None, steps=0, limits=asdict(limits), **dict.fromkeys(_FACTS))
    try:
        require(keys(receipt, _FIELDS) and receipt["schema"] == "qeclang.cyclic_quotient_residual.v1",
                "invalid cyclic quotient residual schema or fields")
        metadata(receipt, limits)
        if receipt["status"] != "checked":
            refusal(receipt, ("chart_certificate", "error", "correction", *_FACTS))
            return {**out, "status": "no_evidence", "reason": "producer retained no quotient classification"}
        require(receipt["reason"] is None, "checked residual has a refusal reason")
        chart = admit_chart(lift, receipt["chart_certificate"], limits, budget)
        require(receipt["source"] == chart.source, "residual source differs from the actual ordered lift")
        _, _, blocks = admitted_paulis(receipt["error"], receipt["correction"], chart.order, limits, budget)
        total_weight = weight(blocks)
        require(type(receipt["weight"]) is int and receipt["weight"] == total_weight, "incorrect residual Pauli weight")
        offsets = row_offsets(lift)
        odd = {"x_checks": syndrome_rows(blocks["z"], offsets["x"], chart.order, budget),
               "z_checks": syndrome_rows(blocks["x"], offsets["z"], chart.order, budget)}
        output_size = sum(map(len, odd.values()))
        if output_size > limits.max_output_sites:
            raise WorkLimitExceeded("verified syndrome exceeds max_output_sites")
        budget.charge(output_size)
        syndromes = {key: sorted(rows) for key, rows in odd.items()}
        wire = receipt["syndrome"]
        require(keys(wire, syndromes), "invalid syndrome fields")
        for key, expected in syndromes.items():
            require(type(wire[key]) is list and len(wire[key]) == len(expected)
                    and all(type(x) is int and x == y for x, y in zip(wire[key], expected)),
                    "syndrome differs from the original check incidences")
        coords = multipliers = None
        classification = "detectable"
        if any(odd.values()):
            require(receipt["coordinates"] is None and receipt["stabilizer_multipliers"] is None,
                    "detectable residual carries an unverified quotient claim")
        else:
            require(keys(receipt["coordinates"], SECTORS) and keys(receipt["stabilizer_multipliers"], SECTORS),
                    "closed residual requires both sector coordinates and multipliers")
            coords, multipliers = {}, {}
            for sector in SECTORS:
                coords[sector], multipliers[sector] = _reconstruct(
                    chart, sector, receipt["coordinates"][sector], receipt["stabilizer_multipliers"][sector],
                    offsets, blocks[sector], budget)
            classification = "logical" if any(any(v != "0x0" for v in pair) for pair in coords.values()) else "stabilizer"
        require(receipt["classification"] == classification, "incorrect residual classification")
        out.update(status="checked", source=chart.source, weight=total_weight, syndrome=syndromes,
                   coordinates=coords, stabilizer_multipliers=multipliers, classification=classification)
    except UnsupportedChart as exc:
        out.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (ValueError, TypeError, KeyError) as exc:
        out.update(reason=str(exc))
    out["steps"] = budget.used
    return out
