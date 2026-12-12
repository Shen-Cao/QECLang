"""Fixed order-63 coordinate maps for compact witnesses and their readers."""
from pathlib import Path
import sys

if __package__:
    from . import check_126 as code, independent_upper as algebra
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import check_126 as code
    import independent_upper as algebra


SCHEMA = "qeclang.order63_compact.v1"


def images(s, t, p=0, q=0):
    """Generate all anchored images of the seed and the compensating word.

    Multiplying a seed by a monomial translates its support. Translate the
    corresponding half of the logical by the inverse monomial so that the
    two syndrome products still agree.
    """
    for unit in algebra.UNITS:
        left = algebra._variants(s, p, unit)
        right = algebra._variants(t, q, unit)
        for x, a in left:
            for y, b in right:
                yield x | (y << algebra.L), a | (b << algebra.L)


def winning_images():
    """The displayed physical row exponents have syndrome supports -A and B."""
    s = sum(1 << (-j % algebra.L) for j in code.A)
    t = sum(1 << j for j in code.B)
    orbit = {key for key, _ in images(s, t)}
    if len(orbit) != 900:
        raise ArithmeticError("unexpected maximizing orbit size")
    return orbit


def expand_common(masks):
    """Take all unit substitutions of the proposed common word masks."""
    words = {algebra._move(word, unit, 0) for word in masks for unit in algebra.UNITS}
    return sorted(words, key=lambda w: (w.bit_count(), w))


def residues(masks):
    """Return the uncovered anchored pairs and per-seed gcds for proof production."""
    classes = algebra._catalog()
    signatures = {word: g for g, seeds in classes.items() for word in seeds}
    _, _, pending = algebra._required(classes, expand_common(masks))
    orbit = winning_images()
    if not orbit <= pending:
        raise ArithmeticError("a proposed upper word conflicts with the maximizing orbit")
    pending.difference_update(orbit)
    return pending, signatures
