"""Exact logical class masses for independent Z flips on a simplex product."""
from fractions import Fraction

from qeclang.constructions.simplex_product import simplex_product_shape
from qeclang.decoding.walsh import WalshLimitExceeded
from .product import _check_word, _split
from .trellis import _columns, _physical, _valid_limits


def admit_posterior(m, length=None, *, numerator, denominator, max_sites=1_000_000,
                    max_states=1_000_000, max_work=100_000_000, max_bits=128_000_000,
                    max_mass_bits=4096):
    """Bound two layers of edge-mask and logical-label cells before allocation."""
    _valid_limits(max_sites, max_states, max_work, max_bits, 0)
    if type(max_mass_bits) is not int or not 0 <= max_mass_bits <= 4096:
        raise ValueError("max_mass_bits must be an integer in 0..4096")
    if (type(numerator) is not int or type(denominator) is not int
            or not 0 <= numerator <= denominator < 2**63 or denominator == 0):
        raise ValueError("expected a rational probability in [0,1] with bounded integer components")
    if type(m) is not int or m < 2 or (length is not None and (type(length) is not int or length < 2)):
        raise ValueError("expected integer family parameters at least two")
    try:
        shape = simplex_product_shape(m, length, max_sites=max_sites)
    except ValueError as exc:
        raise WalshLimitExceeded("posterior product exceeds max_sites") from exc
    p = Fraction(numerator, denominator)
    n, b, r, sites = (shape[k] for k in ("n", "length", "seed_rows", "n_qubits"))
    # The class label contributes m bits beyond the r edge bits.
    if n >= max_states.bit_length():
        raise WalshLimitExceeded("posterior state space exceeds max_states")
    states = 1 << n
    work = b*(n+1)*states
    if work > max_work:
        raise WalshLimitExceeded(f"posterior exceeds max_work (requires {work})")
    mass_bits = sites*(p.denominator-1).bit_length()+1
    count_bits = n*b+1
    if max(mass_bits, count_bits) > max_mass_bits:
        raise WalshLimitExceeded("mass or multiplicity exceeds max_mass_bits")
    cell = mass_bits + count_bits + sites.bit_length() + sites
    bits = 2*states*cell + n*n + b*r + (r+1)*mass_bits
    if bits > max_bits:
        raise WalshLimitExceeded(f"posterior exceeds max_bits (requires {bits})")
    return dict(shape=shape, numerator=p.numerator, denominator=p.denominator, states=states,
                work=work, payload_bits=bits, mass_bits=mass_bits, count_bits=count_bits)


def _variable(layer, delta, bit, flip, stay):
    """Propagate every mass while minimizing and counting in a separate component."""
    out = [None]*len(layer)
    for key, skip in enumerate(layer):
        take = layer[key ^ delta]
        if take is None:
            if skip is not None:
                out[key] = (stay*skip[0], skip[1], skip[2], skip[3])
        elif skip is None:
            out[key] = (flip*take[0], 1+take[1], take[2], take[3] | bit)
        else:
            mass = stay*skip[0] + flip*take[0]
            if take[1]+1 < skip[1]:
                out[key] = (mass, take[1]+1, take[2], take[3] | bit)
            else:
                count = skip[2] + take[2] if take[1]+1 == skip[1] else skip[2]
                out[key] = (mass, skip[1], count, skip[3])
    return out


def _edges(layer, target, shift, mask, factors):
    out = [None]*len(layer)
    for key, info in enumerate(layer):
        if info is not None:
            mass, cost, count, path = info
            destination = key ^ target
            edge = destination & mask
            weight = edge.bit_count()
            out[destination] = (mass*factors[weight], cost+weight, count, path | (edge << shift))
    return out


def _transfer(policy, slices):
    shape = policy["shape"]
    m, n, r, b = (shape[k] for k in ("m", "n", "seed_rows", "length"))
    flip = policy["numerator"]
    stay = policy["denominator"] - flip
    factors = [flip**w * stay**(r-w) for w in range(r+1)]
    columns = _columns(shape)
    for j in range(m):
        columns[(1 << j)-1] |= 1 << (r+j)
    layer = [None]*policy["states"]
    layer[0] = (1, 0, 1, 0)
    for j in range(b):
        base = j*(n+r)
        target = sum(1 << i for i in slices.get(j, ()))
        for i, column in enumerate(columns):
            layer = _variable(layer, column, 1 << (base+i), flip, stay)
        if j+1 < b:
            layer = _edges(layer, target, base+n, (1 << r)-1, factors)
    final = [layer[(label << r) | target] for label in range(1 << m)]
    if any(cell is None for cell in final):
        raise ArithmeticError("missing feasible logical class")
    return final


def _ratio(a, b):
    value = Fraction(a, b)
    return [value.numerator, value.denominator]


def decode_simplex_posterior(m, syndrome, length=None, *, numerator, denominator, max_sites=1_000_000,
                             max_states=1_000_000, max_work=100_000_000, max_bits=128_000_000,
                             max_mass_bits=4096):
    """Find a most probable Z-stabilizer class under IID Z-only site noise.

    All class masses use the same denominator d**N, where a/d is the
    reduced input probability. Conditional probabilities divide each mass
    by their sum. The reported correction minimizes Hamming weight within
    a MAP class, preferring the lightest such class and then its lowest
    label. Impossible observations have no conditional decision.
    """
    policy = admit_posterior(m, length, numerator=numerator, denominator=denominator,
                             max_sites=max_sites, max_states=max_states, max_work=max_work,
                             max_bits=max_bits, max_mass_bits=max_mass_bits)
    shape = policy["shape"]
    slices, _, _ = _split(syndrome, shape)
    final = _transfer(policy, slices)
    masses = [c[0] for c in final]
    minima = [c[1] for c in final]
    minimum = min(minima)
    light = [i for i, cost in enumerate(minima) if cost == minimum]
    normalizer = sum(masses)
    total = policy["denominator"]**shape["n_qubits"]
    if not 0 <= normalizer <= total or (normalizer == 0 and 0 < policy["numerator"] < policy["denominator"]):
        raise ArithmeticError("invalid evidence mass")
    result = dict(schema="qeclang.simplex_posterior.v1", status="impossible_observation",
                  noise_model="iid_z", m=m, length=shape["length"], n=shape["n_qubits"],
                  probability=[policy["numerator"], policy["denominator"]], syndrome=list(syndrome),
                  masses=masses, normalizer=normalizer, syndrome_probability=_ratio(normalizer, total),
                  class_minima=minima, class_minimizers=[c[2] for c in final], minimum_weight=minimum,
                  minimum_labels=light, map_labels=[], label=None, correction=None, correction_weight=None,
                  map_success=None, best_minimum_success=None, strict_reversal=None,
                  states=policy["states"], work=policy["work"], payload_bits=policy["payload_bits"])
    if normalizer:
        best = max(masses)
        labels = [i for i, mass in enumerate(masses) if mass == best]
        selected = min(labels, key=lambda i: (minima[i], i))
        word = _physical(final[selected][3], shape["n"], shape["seed_rows"], shape["length"])
        if len(word) != minima[selected] or _check_word(shape, syndrome, word) != selected:
            raise ArithmeticError("MAP correction failed physical verification")
        best_light = max(masses[i] for i in light)
        result.update(status="exact", label=selected, map_labels=labels, correction=word,
                      correction_weight=len(word), map_success=_ratio(best, normalizer),
                      best_minimum_success=_ratio(best_light, normalizer), strict_reversal=best_light < best)
    return result
