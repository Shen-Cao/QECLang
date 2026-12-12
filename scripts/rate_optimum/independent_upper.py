"""Independently check d <= 10 at k >= 28, and d <= 8 at k = 28.

The family consists of all ordered five-term binary seeds at order 63.
Work with syndrome masks s=A*, t=B in R=GF(2)[x]/(f), f=x^63+1. Their
syndrome image is the ideal (g) for g=gcd(f,s,t), of dimension 63-deg(g).
The other sector has the same rank by reciprocal substitution and block
exchange. Thus k=2 deg(g). A Z word (p,q) is closed if sp=tq in R. Every
boundary (t*r,s*r) has both components divisible by g, so a closed word
with at least one nondivisible component is a logical.

Only candidate masks and seed supports are extracted from the input.
All eligible positions are reconstructed from scratch. Independent cyclic
shifts of s and t can place each support at zero. Compensating shifts of
p and q preserve the test above and the weight. Each pair admits 5*5
anchoring shifts, and each anchored pair admits 63*63 inverse shifts.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, islice
import json
from math import comb, gcd
from pathlib import Path


L = 63
MODULUS = (1 << L) | 1
MASK = (1 << L) - 1
UNITS = tuple(u for u in range(1, L) if gcd(u, L) == 1)
MAX_FILES = 64
MAX_BYTES = 64_000_000
MAX_ANCHORS = 512


def _gcd(a, b):
    """Binary polynomial gcd with odd a. Powers of x in b can be discarded."""
    if not a & 1:
        raise ValueError("expected a constant coefficient of one")
    while b:
        b >>= (b & -b).bit_length() - 1
        if b < a:
            a, b = b, a
        b ^= a
    return a


def _rem(value, divisor):
    while value.bit_length() >= divisor.bit_length():
        value ^= divisor << (value.bit_length() - divisor.bit_length())
    return value


def _sites(word):
    while word:
        bit = word & -word
        yield bit.bit_length() - 1
        word ^= bit


def _product(a, b):
    result = 0
    for j in _sites(b):
        result ^= a << j
    return _rem(result, MODULUS)


def _move(word, unit, shift):
    return sum(1 << ((unit * i + shift) % L) for i in _sites(word))


def _catalog():
    """Only masks individually admitting degree >= 14 can participate."""
    classes, visited = defaultdict(list), 0
    for a, b, c, d in combinations(range(1, L), 4):
        word = 1 | (1 << a) | (1 << b) | (1 << c) | (1 << d)
        g = _gcd(MODULUS, word)
        visited += 1
        if g.bit_length() >= 15:
            classes[g].append(word)
    if visited != comb(L - 1, 4):
        raise ArithmeticError("incomplete fixed-weight traversal")
    return classes


def _mask(text, width):
    if type(text) is not str or len(text) > 2 + (width + 3) // 4:
        raise ValueError("invalid witness mask length")
    word = int(text, 16)
    if word <= 0 or word.bit_length() > width or hex(word) != text:
        raise ValueError("invalid witness mask")
    return word


def _words(screen):
    groups = screen["groups"]
    if type(groups) is not list or len(groups) > MAX_FILES:
        raise ValueError("invalid common word list")
    candidates = set()
    for group in groups:
        if group["bound"] is not None:
            word = _mask(group["bound"]["word"], L)
            if word.bit_count() <= 10:
                candidates.update(_move(word, u, 0) for u in UNITS)
    return sorted(candidates, key=int.bit_count)


def _cap(k):
    return 8 if k == 28 else 10


def _required(classes, candidates):
    """Directly test (w,0) for every exact gcd class before listing residual pairs."""
    common, pending = {}, set()
    population, weights = Counter(), Counter()
    for a, left in classes.items():
        for b, right in classes.items():
            g = _gcd(a, b)
            k = 2 * (g.bit_length() - 1)
            if k < 28:
                continue
            population[k] += len(left) * len(right)
            if g not in common:
                common[g] = next((w.bit_count() for w in candidates if w.bit_count() <= _cap(k)
                                  and not _product(g, w) and _rem(w, g)), None)
            if common[g] is None:
                pending.update(s | (t << L) for s in left for t in right)
            else:
                weights[k] = max(weights[k], common[g])
    return population, weights, pending


def _seed(data, sign):
    sites = data["entries"][0][0]
    if (type(sites) is not list or len(sites) != 5 or any(
            type(item) is not list or len(item) != 1 or type(item[0]) is not int
            or not 0 <= item[0] < L for item in sites)):
        raise ValueError("expected five native cyclic offsets")
    positions = {sign * item[0] % L for item in sites}
    if len(positions) != 5 or 0 not in positions:
        raise ValueError("expected a distinct anchored support")
    return sum(1 << j for j in positions)


def _witness(s, t, assessment):
    # Two simple algebraic possibilities can supply the word even when
    # the retained portfolio omitted a physical certificate.
    if s == t:
        return 1, 1
    if _product(s, s) == t:
        return s, 1
    nodes = assessment["receipt"]["program"]["nodes"]
    if type(nodes) is not list or len(nodes) > 128:
        raise ValueError("invalid candidate witness program")
    for node in nodes:
        if node["op"] == "css.import_witness":
            certificate = node["params"]["certificate"]["certificate"]
            if certificate["sector"] == "z":
                word = _mask(certificate["operator"], 2 * L)
                return word & MASK, word >> L
    raise ValueError("missing physical Z witness for an uncovered representative")


def _variants(seed, word, u):
    return [(_move(seed, u, -u * j), _move(word, u, u * j)) for j in _sites(seed)]


def _cover(s, t, p, q, pending, signatures, weights):
    """Generate all anchored images and test each new ordered pair itself."""
    for unit in UNITS:
        left = _variants(s, p, unit)
        right = _variants(t, q, unit)
        for x, a in left:
            for y, b in right:
                key = x | (y << L)
                if key not in pending:
                    continue
                g = _gcd(signatures[x], signatures[y])
                k = 2 * (g.bit_length() - 1)
                weight = a.bit_count() + b.bit_count()
                if (not 0 < weight <= _cap(k) or _product(x, a) != _product(y, b)
                        or not (_rem(a, g) or _rem(b, g))):
                    raise ValueError("candidate fails physical closure, nonmembership or weight")
                pending.remove(key)
                weights[k] = max(weights[k], weight)


def _anchors(evidence):
    if type(evidence) is not list or len(evidence) > MAX_FILES:
        raise ValueError("invalid coverage list")
    total = 0
    for row in evidence:
        groups, assessments = row["cover"]["groups"], row["assessments"]
        if type(groups) is not list or type(assessments) is not list:
            raise ValueError("invalid list of representatives or witnesses")
        total += len(groups)
        if total > MAX_ANCHORS:
            raise ValueError("too many representative inputs")
        for group, assessment in zip(groups, assessments, strict=True):
            raw = group["construction"]
            yield _seed(raw["a"], -1), _seed(raw["b"], 1), assessment


def verify_data(screen, evidence):
    """Return a ceiling only after all independently counted pairs have evidence."""
    candidates = _words(screen)
    classes = _catalog()
    signatures = {s: g for g, supports in classes.items() for s in supports}
    population, weights, pending = _required(classes, candidates)
    initial = len(pending)
    anchors = 0
    for s, t, assessment in _anchors(evidence):
        if (s | (t << L)) in pending:
            p, q = _witness(s, t, assessment)
            _cover(s, t, p, q, pending, signatures, weights)
            anchors += 1
    anchored = sum(population.values())
    if any((c * L * L) % 25 for c in population.values()):
        raise ArithmeticError("nonintegral anchor incidence count")
    verified = not pending and population[28] > 0 and all(weights[k] > 0 for k in population)
    return dict(status="verified" if verified else "incomplete", order=L, weight_a=5, weight_b=5, min_k=28,
                eligible_anchored_pairs=anchored, eligible_pairs=anchored * L * L // 25,
                common_anchored_pairs=anchored - initial, explicit_anchored_pairs=initial - len(pending),
                unchecked_anchored_pairs=len(pending), witness_templates=anchors,
                upper_bound=max(weights.values()) if verified else None,
                upper_bound_k28=weights[28] if verified else None,
                populations=[dict(k=k, anchored=c, unrestricted=c * L * L // 25,
                                  upper_bound=weights[k] if verified else None)
                             for k, c in sorted(population.items())])


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def verify(path):
    """Read one optimum JSON file or a directory with screen and coverage files."""
    remaining = MAX_BYTES
    digests = {}

    def read(file):
        nonlocal remaining
        with file.open("rb") as stream:
            payload = stream.read(remaining + 1)
        remaining -= len(payload)
        if remaining < 0:
            raise ValueError("input byte limit exceeded")
        digests[file.name] = sha256(payload).hexdigest()
        return json.loads(payload.decode("utf-8"), object_pairs_hook=_object)

    path = Path(path)
    if path.is_dir():
        files = list(islice(path.glob("coverage-0x*.json"), MAX_FILES + 1))
        if len(files) > MAX_FILES:
            raise ValueError("too many input files")
        screen, evidence = read(path / "screen.json"), [read(item) for item in sorted(files)]
    else:
        data = read(path)
        screen, evidence = data["screen"], data["evidence"]
    return {**verify_data(screen, evidence), "sha256": digests}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check distance ceilings for all eligible order-63 pairs")
    parser.add_argument("input", help="a rate-optimum benchmark directory or its optimum.json")
    try:
        report = verify(parser.parse_args().input)
    except (ValueError, TypeError, KeyError, OSError, IndexError, RecursionError) as exc:
        report = dict(status="invalid_input", reason=str(exc))
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report["status"] == "verified" else 2)
