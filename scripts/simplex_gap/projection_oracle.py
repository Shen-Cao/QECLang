"""Compare simplex projection and trellis decoding with exhaustive enumerations.

The four admitted products have at most eighteen qubits. One unit of
max_words covers one binary vector in either enumeration. Each decoder is
queried once per physical syndrome, outside that enumeration budget.
"""
from qeclang.algebra.binary import set_bits
from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.constructions.simplex import simplex_check
from qeclang.decoding.simplex import decode_simplex_product, decode_simplex_trellis


def _minima(checks):
    """Group all words by the actual matrix product and keep every lightest tie."""
    table = [[] for _ in range(1 << checks.nrows)]
    for word in range(1 << checks.ncols):
        best = table[checks.matvec(word)]
        if best and word.bit_count() < best[0].bit_count():
            best.clear()
        if not best or word.bit_count() == best[0].bit_count():
            best.append(word)
    if not all(table):
        raise ArithmeticError("unreachable syndrome in a full-rank product or seed")
    return table


def _collapse(word, blocks, length):
    mask = (1 << length) - 1
    return sum((((word >> (i*length)) & mask).bit_count() % 2) << i for i in range(blocks))


def _label(projection, m):
    return sum(((projection >> ((1 << j)-1)) & 1) << j for j in range(m))


def _expect(result, key, value):
    if key not in result or type(result[key]) is not type(value) or result[key] != value:
        raise ArithmeticError(f"decoder disagrees with enumeration on {key}")


def _check_labels(result, key, expected):
    labels = result.get(key)
    if (type(labels) is not list or any(type(x) is not int for x in labels)
            or labels != sorted(expected)):
        raise ArithmeticError(f"decoder disagrees with enumeration on {key}")


def _check_projection(result, m, minima):
    _expect(result, "projected_minimum", minima[0].bit_count())
    _expect(result, "projected_multiplicity", len(minima))
    _check_labels(result, "projected_labels", [_label(word, m) for word in minima])


def _check_correction(result, m, length, seed, code, sx):
    support = result.get("correction")
    if (type(support) is not list or any(type(i) is not int or not 0 <= i < code.n for i in support)
            or support != sorted(set(support))):
        raise ArithmeticError("invalid correction support")
    word = sum(1 << i for i in support)
    if code.hx.matvec(word) != sx:
        raise ArithmeticError("correction has the wrong physical syndrome")
    projection = _collapse(word, seed.ncols, length)
    if seed.matvec(projection) != _collapse(sx, seed.nrows, length):
        raise ArithmeticError("physical and seed syndromes disagree")
    _expect(result, "label", _label(projection, m))
    return word


def _check_claim(result, truth, single):
    minimum = truth["minimum_weight"]
    lower, upper = result.get("lower_bound"), result["upper_bound"]
    if type(lower) is not int or not 0 <= lower <= minimum <= upper:
        raise ArithmeticError("bounds exclude the physical minimum")
    exact = lower == upper
    _expect(result, "status", "exact" if exact else "bounded")
    _expect(result, "minimum_weight", minimum if exact else None)
    if single and not exact:
        raise ArithmeticError("unresolved single-slice syndrome")
    for key in ("multiplicity", "logical_classes"):
        if single or key not in result or result[key] is not None:
            _expect(result, key, truth[key])
    return exact


def _check_trellis(result, word, minima, truth, labels):
    _expect(result, "status", "exact")
    for key, value in truth.items():
        _expect(result, key, value)
    if word not in minima:
        raise ArithmeticError("trellis correction is not a minimum physical word")
    for key in ("lower_bound", "upper_bound"):
        _expect(result, key, truth["minimum_weight"])
    _check_labels(result, "optimal_labels", labels)


def oracle(m, length, *, max_words=1_000_000):
    """Check every syndrome including zero against all physical Z words."""
    if (type(m) is not int or type(length) is not int
            or (m, length) not in ((2, 2), (2, 3), (2, 4), (3, 2))):
        raise ValueError("expected m=2 with length 2..4 or m=3 with length 2")
    if type(max_words) is not int or not 0 <= max_words < 2**63:
        raise ValueError("max_words must be a bounded nonnegative integer")
    seed = simplex_check(m)
    code = hypergraph_product(seed, repetition_check(length))
    words = (1 << code.n) + (1 << seed.ncols)
    if words > max_words:
        raise ValueError("full product and seed sweeps exceed max_words")
    physical, projected = _minima(code.hx), _minima(seed)
    # The kernel of this map is exactly row(Hz), independent of the decoder's label.
    quotient = code.hz.nullspace()
    exact = counted = single_slice = projected_tight = 0
    trellis_exact = 0
    total_minimizers = total_minimizing_classes = 0
    histogram = {}
    examples = []
    for sx, minima in enumerate(physical):
        syndrome = list(set_bits(sx))
        single = len({i % length for i in syndrome}) <= 1
        tags = {(quotient.matvec(w), _label(_collapse(w, seed.ncols, length), m)) for w in minima}
        classes = {tag for tag, _ in tags}
        labels = {label for _, label in tags}
        if len(classes) != len(tags) or len(labels) != len(tags):
            raise ArithmeticError("projection labels do not separate minimizing logical classes")
        truth = dict(minimum_weight=minima[0].bit_count(), multiplicity=len(minima),
                     logical_classes=len(classes))
        result = decode_simplex_product(m, syndrome, length)
        _check_projection(result, m, projected[_collapse(sx, seed.nrows, length)])
        word = _check_correction(result, m, length, seed, code, sx)
        _expect(result, "upper_bound", word.bit_count())
        resolved = _check_claim(result, truth, single)
        trellis = decode_simplex_trellis(m, syndrome, length)
        word = _check_correction(trellis, m, length, seed, code, sx)
        _check_trellis(trellis, word, minima, truth, labels)
        trellis_exact += 1
        key = str(truth["minimum_weight"])
        histogram[key] = histogram.get(key, 0) + 1
        total_minimizers += truth["multiplicity"]
        total_minimizing_classes += truth["logical_classes"]
        projected_tight += result["projected_minimum"] == truth["minimum_weight"]
        single_slice += single
        exact += resolved
        counted += result["multiplicity"] is not None and result["logical_classes"] is not None
        if not resolved and len(examples) < 5:
            examples.append(dict(syndrome=syndrome, lower_bound=result["lower_bound"],
                                 upper_bound=result["upper_bound"], **truth))
    return dict(schema="qeclang.simplex_projection_oracle.v1", m=m, length=length, n=code.n,
                words=words, syndromes=len(physical), single_slice=single_slice, exact=exact,
                bounded=len(physical)-exact, counted=counted, projected_tight=projected_tight,
                trellis_exact=trellis_exact, newly_resolved=trellis_exact-exact,
                trellis_class_counts_checked=trellis_exact, newly_counted=trellis_exact-counted,
                total_minimizers=total_minimizers, total_minimizing_classes=total_minimizing_classes,
                minimum_histogram=histogram, unresolved_examples=examples)
