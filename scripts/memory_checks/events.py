"""Offline GF(2) propagation and independent probability checks for flat strict DEMs."""

from collections import Counter, defaultdict
from math import expm1, fsum, log1p
import re

from .packet import digest, equal, fields, require

# Order in an event row is lexicographic in I,X,Y,Z, omitting the identity.
BRANCHES = {
    "X_ERROR": ("X",),
    "Z_ERROR": ("Z",),
    "DEPOLARIZE1": ("X", "Y", "Z"),
    "DEPOLARIZE2": (
        "IX",
        "IY",
        "IZ",
        "XI",
        "XX",
        "XY",
        "XZ",
        "YI",
        "YX",
        "YY",
        "YZ",
        "ZI",
        "ZX",
        "ZY",
        "ZZ",
    ),
}
TOLERANCE = 2e-14


def _propagate(ir, measurements):
    """Pull all output parities back through the Clifford suffix in one sweep."""
    outputs = ir["detectors"] + ir["observables"]
    masks = [0] * measurements
    for bit, support in enumerate(outputs):
        for index in support:
            masks[index] ^= 1 << bit
    x = [0] * ir["n_qubits"]
    z = x.copy()
    locations = []
    for i in reversed(range(len(ir["operations"]))):
        op = ir["operations"][i]
        gate, targets = op["name"], op["targets"]
        if gate == "TICK":
            continue
        q = targets[0]
        if gate == "M":
            x[q], z[q] = masks.pop(), 0
        elif gate == "MX":
            x[q], z[q] = 0, masks.pop()
        elif gate == "R":
            x[q] = z[q] = 0
        elif gate == "H":
            x[q], z[q] = z[q], x[q]
        elif gate == "CX":
            t = targets[1]
            x[q] ^= x[t]
            z[t] ^= z[q]
        else:
            responses = []
            for branch in BRANCHES[gate]:
                response = 0
                for p, site in zip(branch, targets, strict=True):
                    if p in "XY":
                        response ^= x[site]
                    if p in "ZY":
                        response ^= z[site]
                responses.append(response)
            locations.append((i, responses, op["probability"]))
    require(not masks, "measurement count mismatch")
    return locations[::-1]


def _columns(model, nd, nl, terms):
    """Admit only the observed flat, undecomposed, positive error instructions."""
    text = model["text"]
    require(
        type(text) is str and text.count(" ") <= 1_000_000 and text.count("\n") < terms,
        "DEM instruction budget",
    )
    rows = [[] for _ in range(nd + nl)]
    probabilities, masks = [], {}
    degrees = Counter()
    maximum = 0
    for column, line in enumerate(text.split("\n")):
        require(0 < len(line) <= 8192 and line.count(" ") <= nd + nl, "DEM line budget")
        head, *labels = line.split(" ")
        require(
            re.fullmatch(r"error\([0-9.eE+-]{1,40}\)", head) is not None, "invalid DEM instruction"
        )
        p = float(head[6:-1])
        require(0 < p < 1, "invalid DEM probability")
        mask = degree = 0
        for label in labels:
            require(
                re.fullmatch(r"[DL](0|[1-9][0-9]{0,2})", label) is not None, "invalid DEM target"
            )
            site = int(label[1:])
            det = label.startswith("D")
            require(site < (nd if det else nl), "out-of-range DEM target")
            bit = site if det else nd + site
            require(not (mask >> bit & 1), "duplicate DEM target")
            mask |= 1 << bit
            rows[bit].append(column)
            degree += det
        require(mask and mask not in masks, "empty or repeated DEM response")
        masks[mask] = column
        probabilities.append(p)
        degrees[degree] += 1
        maximum = max(maximum, len(labels))
    isolated = [i for i in range(nd) if not rows[i]]
    missing = [i for i in range(nl) if not rows[nd + i]]
    require(not missing, "missing logical column")
    require(not isolated, "isolated detector")
    count = len(probabilities)
    mapping = dict(
        schema="qeclang.detector_model.v1",
        checks=dict(rows=rows[:nd], ncols=count),
        observables=dict(rows=rows[nd:], ncols=count),
        probabilities=probabilities,
    )
    equal(model["model_sha256"], digest(mapping), "imported H,L,p mismatch")
    targets = sum(map(len, rows))
    stats = dict(
        mechanisms=count,
        probabilities=count,
        distinct_probabilities=len(set(probabilities)),
        targets=targets,
        detector_targets=sum(map(len, rows[:nd])),
        max_targets=maximum,
        min_p=min(probabilities),
        max_p=max(probabilities),
        hyperedges=sum(n for d, n in degrees.items() if d > 2),
        logical_only=degrees[0],
        isolated=isolated,
        missing_logicals=missing,
    )
    return masks, probabilities, stats


def _distribution(width, locations):
    """Enumerate every output by successive XOR convolution, including silent branches."""
    mass = [0.0] * (1 << width)
    mass[0] = 1.0
    for _, responses, p in locations:
        step = [v * (1 - p) for v in mass]
        for mask, count in Counter(responses).items():
            weight = p * count / len(responses)
            for i, v in enumerate(mass):
                step[i ^ mask] += weight * v
        mass = step
    require(abs(fsum(mass) - 1) < 1e-12, "joint probability normalization")
    return mass


def check_events(ir, model, measurements, terms):
    fields(model, "status text model_sha256 events", "invalid DEM fields")
    equal(model["status"], "compiled", "missing strict conversion")
    nd, nl = len(ir["detectors"]), len(ir["observables"])
    index, ps, stats = _columns(model, nd, nl, terms)
    locations = _propagate(ir, measurements)
    events = model["events"]
    require(type(events) is list and len(events) == len(locations), "incomplete event table")
    factors = defaultdict(list)
    silent = 0
    classes = Counter()
    for row, (i, responses, p) in zip(events, locations, strict=True):
        expected = []
        # For a uniform m-branch depolarizer, a nonconstant output character
        # is negative on (m+1)/2 branches. Match its expectation by factoring
        # that many identical Bernoulli biases. Equal masks compose by XOR.
        half = (len(responses) + 1) // 2
        log_bias = log1p(-2 * p * half / len(responses)) / half
        for response in responses:
            if response:
                require(response in index, "missing physical response")
                factors[response].append(log_bias)
                expected.append(index[response])
            else:
                silent += 1
                expected.append(-1)
        equal(row, [i, expected], "single-fault event mismatch")
        op = ir["operations"][i]
        data = op["targets"][0] < ir["n_data"]
        if op["name"] == "DEPOLARIZE1":
            kind = "storage" if data else "after_h"
        elif op["name"] == "DEPOLARIZE2":
            kind = "after_cx"
        elif data:
            kind = "final_readout"
        else:
            kind = "reset" if ir["operations"][i - 1]["name"] == "R" else "ancilla_readout"
        classes[kind] += 1
    require(factors.keys() == index.keys(), "unexplained DEM column")
    error = max(abs(-0.5 * expm1(fsum(factors[mask])) - ps[j]) for mask, j in index.items())
    require(error <= TOLERANCE, "DEM probability disagrees with physical branches")
    require(sum(len(r) for _, r, _ in locations) == terms, "incomplete fault coverage")
    stats.update(
        locations=len(locations),
        locations_by_class=dict(classes),
        silent_branches=silent,
        max_probability_error=error,
        joint_outputs=None,
    )
    width = nd + nl
    if width <= 14:
        physical = _distribution(width, locations)
        independent = _distribution(width, ((j, [m], ps[j]) for m, j in index.items()))
        difference = fsum(abs(a - b) for a, b in zip(physical, independent, strict=True)) / 2
        require(difference < 1e-12, "joint output distributions disagree")
        stats.update(joint_outputs=1 << width, total_variation=difference)
    return stats
