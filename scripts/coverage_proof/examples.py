"""Recover local coverage cuts on deterministic binary syndrome search paths."""
from dataclasses import dataclass
from pathlib import Path

from qeclang.algebra import BinaryMatrix
from qeclang.constructions.records import load
from qeclang.decoding.branch import BranchDecoder
from qeclang.workflow.lift_relations import check_lift


MANIFEST = Path(__file__).resolve().parents[2] / "examples" / "constructions" / "cyclic_126_30_10.json"
SYNDROME = 0x2B221C3F04CC08E1
PATHS = {"node": (63, 125, 5, 52, 29), "child": (69, 59, 9, 56, 125), "small": ()}


@dataclass(frozen=True)
class Step:
    """One visited node, with candidate sites in the decoder's traversal order."""
    visit: int
    selected: int
    residual: int
    forbidden: int
    remaining: int
    choices: tuple[int, ...]
    blocked: int


def _problem(name):
    if name == "small":
        return BinaryMatrix((31, 1, 1, 1, 2, 4, 8, 16), 5), 255, 2, None
    if name not in ("node", "child"):
        raise ValueError("expected node, child or small")
    lift = load(MANIFEST)
    code = lift.lower(max_sites=126, max_blocks=4, max_bits=5*63**2)
    check_lift(lift, code)
    return code.hz, SYNDROME, 9, 68 if name == "child" else None


def _visits(checks, syndrome, radius):
    states = []

    class Recorder(BranchDecoder):
        def _choices(self, syndrome, forbidden, remaining):
            choices, blocked = super()._choices(syndrome, forbidden, remaining)
            states.append((syndrome, forbidden, remaining, tuple(reversed(choices)), blocked))
            return choices, blocked

    decoder = Recorder(checks, max_weight=radius, max_nodes=1024, bound="coverage")
    answer = decoder.decode(syndrome)
    # The successful leaf stops immediately, before asking for new choices.
    if answer.status == "budget_exhausted" or len(states) + int(answer.success) != answer.nodes:
        raise ArithmeticError("unexpected traversal or node count")
    return states


def _follow(checks, syndrome, radius, path):
    """Require the original search to visit every reconstructed prefix in order."""
    selected = forbidden = 0
    steps = []
    for visit, state in enumerate(_visits(checks, syndrome, radius), 1):
        residual, excluded, left, choices, blocked = state
        if left != radius - len(steps) or excluded != forbidden:
            continue
        if residual != syndrome ^ checks.matvec(selected):
            continue
        steps.append(Step(visit, selected, residual, forbidden, left, choices, blocked))
        if len(steps) > len(path):
            return tuple(steps)
        site = path[len(steps) - 1]
        if site not in choices or (forbidden | blocked) >> site & 1:
            raise ArithmeticError("prefix follows a forbidden or pruned child")
        # Earlier siblings, including skipped ones, are forbidden for this branch.
        for earlier in choices:
            forbidden |= 1 << earlier
            if earlier == site:
                break
        selected |= 1 << site
    raise ArithmeticError("the search did not visit the requested prefix")


def trace(name):
    """Return all visited steps of the chosen prefix, ending at the cut's parent."""
    checks, syndrome, radius, _ = _problem(name)
    return _follow(checks, syndrome, radius, PATHS[name])


def example(name):
    """Return the original checks, residual syndrome and local cut arguments."""
    checks, syndrome, radius, child = _problem(name)
    step = _follow(checks, syndrome, radius, PATHS[name])[-1]
    packing = BranchDecoder(checks, max_weight=radius)
    sites, _ = packing._choices(step.residual, step.forbidden, step.remaining)
    if not sites or (child is None and step.choices):
        raise ArithmeticError("expected a coverage cut with a surviving packing branch")
    if child is not None and (child not in sites or not (step.blocked >> child & 1)):
        raise ArithmeticError("designated child was not pruned by coverage")
    return checks, step.residual, dict(forbidden=step.forbidden, remaining=step.remaining, child=child)
