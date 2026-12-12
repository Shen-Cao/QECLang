"""Descriptive diagnostics on verified matched 126-qubit memory trials."""
from qeclang.analysis.certificates import certify_css_logical, verify_css_logical
from qeclang.decoding import CSSBPDecoder
from .transcript import ARMS, BP_OPTIONS, SECTORS


def _tally():
    return {"trials": 0, "failures": 0}


def _count(cell, failed):
    cell["trials"] += 1
    cell["failures"] += int(failed)


def _pair(words):
    return int(words["x"], 16), int(words["z"], 16)


def _reproduce(decoder, shot, arm):
    """Require the same valid correction, iteration count and termination per sector."""
    observation = shot["trial"][arm]
    syndrome = observation["syndrome"]
    result = decoder.decode(int(syndrome["sx"], 16), int(syndrome["sz"], 16))
    if not result.success or observation["validated_correction"] is None:
        raise ValueError("the full-budget study requires accepted corrections")
    if (result.x.error, result.z.error) != _pair(observation["validated_correction"]):
        raise ValueError("decoder did not reproduce the recorded correction")
    for name in SECTORS:
        part = getattr(result, name)
        if shot["decoding"][arm][name] != {"iterations": part.iterations, "status": part.status}:
            raise ValueError("decoder termination differs from the trial record")


def _witness(code, observation):
    """Expose the failed component and a closed word with odd overlap."""
    for sector, operator in zip(SECTORS, _pair(observation["residual"]), strict=True):
        same = code.hx if sector == "x" else code.hz
        if same.contains(operator):
            continue
        proof = certify_css_logical(code, sector, operator)
        if not verify_css_logical(code, proof):
            raise ArithmeticError("logical pairing failed verification")
        return {"sector": sector, "operator": hex(operator), "weight": proof.weight,
                "dual": hex(proof.dual), "overlap": (proof.dual & operator).bit_count()}
    raise ValueError("a reported logical failure has no nontrivial component")


class Diagnostics:
    """Compare fallback use and failures within the two known distance radii.

    Always re-decode the lightest observed logical failure on each arm.
    The optional full replay also compares every correction and termination.
    """

    def __init__(self, source, target, probability, replay_all):
        self.decoders = {arm: CSSBPDecoder(code, 2*probability/3, 2*probability/3, **BP_OPTIONS)
                         for arm, code in zip(ARMS, (source, target), strict=True)}
        self.replay_all = replay_all
        self.best = {}
        self.stats = {arm: {"radius": radius, "inside_site_radius": _tally(),
                            "inside_both_sector_radii": _tally(), "by_site_weight": {},
                            "both_bp": _tally(), "any_osd": _tally()}
                      for arm, radius in zip(ARMS, (3, 4), strict=True)}

    def __call__(self, shot):
        trial = shot["trial"]
        x, z = _pair(trial["error"])
        weight = (x | z).bit_count()
        for arm, stats in self.stats.items():
            if self.replay_all:
                _reproduce(self.decoders[arm], shot, arm)
            failed = trial[arm]["outcome"] != "success"
            fallback = any(shot["decoding"][arm][s]["status"] == "osd0" for s in SECTORS)
            _count(stats["any_osd" if fallback else "both_bp"], failed)
            _count(stats["by_site_weight"].setdefault(str(weight), _tally()), failed)
            if weight <= stats["radius"]:
                _count(stats["inside_site_radius"], failed)
            if max(x.bit_count(), z.bit_count()) <= stats["radius"]:
                _count(stats["inside_both_sector_radii"], failed)
            if trial[arm]["outcome"] == "logical_failure" and (
                    arm not in self.best or weight < self.best[arm][0]):
                self.best[arm] = weight, shot

    def finish(self):
        for arm, (weight, shot) in self.best.items():
            decoder = self.decoders[arm]
            if not self.replay_all:
                _reproduce(decoder, shot, arm)
            trial = shot["trial"]
            self.stats[arm]["lightest_observed_failure"] = {
                "trial_index": trial["trial_index"], "error": trial["error"], "site_weight": weight,
                "recovery": trial[arm], "decoding": shot["decoding"][arm],
                "logical_witness": _witness(decoder.code, trial[arm])}
        return self.stats
