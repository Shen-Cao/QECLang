"""Index fixed-weight polynomial multiples by the residues of two sorted halves."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from itertools import combinations

from qeclang.algebra.polynomial import ArithmeticBudget, poly_mod
from ..cyclic_components.relation import child_lift
from ..lifted import LiftedProduct
from .model import COUNT, CyclicDivisorSpec, DivisorLimits, split_size, validate_spec


@dataclass(frozen=True, slots=True)
class _Table:
    start: int
    split: int
    prefixes: tuple
    buckets: tuple
    ends: tuple

    @property
    def size(self):
        return self.ends[-1] if self.ends else 0

    def select(self, index):
        block = bisect_right(self.ends, index)
        # Compatible suffixes occupy a tail of this residue bucket. Its last
        # element is at global rank ends[block]-1, even for a truncated tail.
        right = self.buckets[block][index - self.ends[block]]
        return ((0,) if self.start else ()) + self.prefixes[block] + right

    def rank(self, support):
        if self.start and support[0] != 0:
            raise ValueError("anchored support must contain zero")
        left = support[self.start:self.start+self.split]
        right = support[self.start+self.split:]
        block = bisect_left(self.prefixes, left)
        if block == len(self.prefixes) or self.prefixes[block] != left:
            raise ValueError("support prefix has no compatible completion")
        bucket = self.buckets[block]
        offset = bisect_left(bucket, right)
        if offset == len(bucket) or bucket[offset] != right:
            raise ValueError("support is not divisible by the specified polynomial")
        return self.ends[block] - len(bucket) + offset


def _powers(spec, budget):
    residues = []
    word = 1
    for _ in range(spec.order):
        budget.charge()
        word = poly_mod(word, spec.divisor, budget=budget)
        residues.append(word)
        word <<= 1
    return residues


def _table(spec, weight, powers, budget, limits):
    start, h, t = split_size(spec.order, weight, spec.anchored, budget, limits)
    if not t:
        if start and powers[0]:
            return _Table(start, h, (), (), ())
        return _Table(start, h, ((),), (((),),), (1,))

    def residue(sites):
        value = 0
        for site in sites:
            value ^= powers[site]
        return value

    grouped = defaultdict(list)
    for right in combinations(range(start+h, spec.order), t):
        grouped[residue(right)].append(right)
    # Freeze each suffix list once. Multiple prefixes can share the same tuple.
    buckets = {key: tuple(rows) for key, rows in grouped.items()}
    target = powers[0] if start else 0
    prefixes, matches, ends = [], [], []
    total = 0
    for left in combinations(range(start, spec.order-t), h):
        bucket = buckets.get(target ^ residue(left), ())
        first = bisect_left(bucket, (left[-1]+1,)) if h else 0
        if first < len(bucket):
            total += len(bucket) - first
            prefixes.append(left)
            matches.append(bucket)
            ends.append(total)
    return _Table(start, h, tuple(prefixes), tuple(matches), tuple(ends))


@dataclass(frozen=True, slots=True, init=False)
class CyclicDivisorDomain:
    """An immutable index over ordered syndrome supports (supp(A*), supp(B))."""
    spec: CyclicDivisorSpec
    limits: DivisorLimits
    steps: int
    _a: _Table = field(repr=False)
    _b: _Table = field(repr=False)

    def __new__(cls, *args, **kwargs):
        raise TypeError("use build_cyclic_domain to construct an admitted index")

    @property
    def count_a(self):
        return self._a.size

    @property
    def count_b(self):
        return self._b.size

    @property
    def size(self):
        return self.count_a * self.count_b

    def summary(self):
        return dict(schema=COUNT, status="counted", limits=asdict(self.limits),
                    spec=self.spec.to_dict(), count_a=self.count_a, count_b=self.count_b,
                    size=self.size, dimension_floor=self.spec.dimension_floor, steps=self.steps)

    def select(self, index):
        """Recover the lift at a zero-based pair index. B changes fastest."""
        if type(index) is not int or not 0 <= index < self.size:
            raise ValueError("index outside the cyclic divisor domain")
        i, j = divmod(index, self.count_b)
        order = self.spec.order
        return child_lift(order, tuple(-x % order for x in self._a.select(i)), self._b.select(j))

    def rank(self, lift):
        """Recover the pair index of an exact member in native physical coordinates."""
        if (not isinstance(lift, LiftedProduct) or lift.a.orders != (self.spec.order,)
                or lift.a.shape != (1, 1) or lift.b.shape != (1, 1)):
            raise ValueError("expected a scalar cyclic lift of the specified order")
        a, b = lift.a.rows[0][0].terms, lift.b.rows[0][0].terms
        if len(a) != self.spec.weight_a or len(b) != self.spec.weight_b:
            raise ValueError("seed weights differ from domain specification")
        left = tuple(sorted(-site % self.spec.order for site, in a))
        right = tuple(sorted(site for site, in b))
        return self._a.rank(left) * self.count_b + self._b.rank(right)


def build_cyclic_domain(spec, *, limits=DivisorLimits()):
    """Prepare sorted half-support indices without enumerating the Cartesian product."""
    if not isinstance(limits, DivisorLimits):
        raise TypeError("expected DivisorLimits")
    budget = ArithmeticBudget(limits.max_steps)
    validate_spec(spec, budget, limits)
    powers = _powers(spec, budget)
    tables = {w: _table(spec, w, powers, budget, limits)
              for w in dict.fromkeys((spec.weight_a, spec.weight_b))}
    result = object.__new__(CyclicDivisorDomain)
    for key, value in (("spec", spec), ("limits", limits), ("steps", budget.used),
                       ("_a", tables[spec.weight_a]), ("_b", tables[spec.weight_b])):
        object.__setattr__(result, key, value)
    return result
