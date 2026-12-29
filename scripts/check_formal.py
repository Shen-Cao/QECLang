"""Build Lean proofs, run fixtures, and audit the explicitly allowed kernel axioms."""
from pathlib import Path
import re
import subprocess


_REQUIRED_THEOREMS = {
    "QECLang.dot_xor", "QECLang.span_pairs_zero", "QECLang.check_sound",
    "QECLang.checkRaw_not_in_span", "QECLang.Fixtures.steane_nonmembership",
    "QECLang.checkCSSRaw_sound", "QECLang.checkCSSRaw_not_in_span",
    "QECLang.weight_split", "QECLang.same_syndrome_iff_orthogonal_xor",
    "QECLang.remove_contained_stabilizer_cycle", "QECLang.minimum_no_proper_cycle_subset",
    "QECLang.half_support_criterion", "QECLang.half_support_clipped",
    "QECLang.logical_weight_interval_exact", "QECLang.checkExclusion_sound",
    "QECLang.ExclusionFixtures.every_cycle_trivial",
    "QECLang.eligibleSites_iff", "QECLang.eligibleSites_length",
    "QECLang.eligibleSites_nodup", "QECLang.oneSite_of_nonzero",
    "QECLang.Coverage.paid_xor_le", "QECLang.Coverage.paid_le",
    "QECLang.Coverage.paid_le_child", "QECLang.Coverage.capacityScan_sound",
    "QECLang.Coverage.checkCapacity_sound", "QECLang.Coverage.checkCut_sound",
    "QECLang.Coverage.checkChild_sound", "QECLang.CoverageFixtures.node_excluded",
    "QECLang.CoverageFixtures.child_excluded",
    "QECLang.supportSubset_ones", "QECLang.dot_ones", "QECLang.weight_parity_of_same_syndrome",
    "QECLang.weight_ne_succ_of_same_syndrome", "QECLang.Minimum.paid_eq",
    "QECLang.Minimum.gap_excludes", "QECLang.Minimum.checkMinimum_sound",
    "QECLang.MinimumFixtures.certified",
    "QECLang.Minimum.same_syndrome_append", "QECLang.Minimum.checkRedundant_sound",
    "QECLang.RedundantFixtures.certified",
    "QECLang.Coverage.incidence_exchange", "QECLang.Coverage.price_obstruction",
    "QECLang.Coverage.impossible_gap",
    "QECLang.PriceSeparation.charge_positive", "QECLang.PriceSeparation.obstructed",
    "QECLang.PriceSeparation.minimum", "QECLang.PriceSeparation.weight_four",
    "QECLang.BinaryRank.imageMem", "QECLang.BinaryRank.length_le_cover",
    "QECLang.BinaryRank.allBits_size", "QECLang.BinaryRank.allBits_unique",
    "QECLang.BinaryRank.pow2_reflect", "QECLang.BinaryRank.extendSpan",
    "QECLang.BinaryRank.mem_elements", "QECLang.BinaryRank.elements_unique",
    "QECLang.BinaryRank.elements_size", "QECLang.BinaryRank.act_zero",
    "QECLang.BinaryRank.act_ident", "QECLang.BinaryRank.act_xor",
    "QECLang.BinaryRank.act_mul", "QECLang.BinaryRank.mul_assoc",
    "QECLang.BinaryRank.mul_ident", "QECLang.BinaryRank.act_in_span",
    "QECLang.BinaryRank.span_iff_coeff", "QECLang.BinaryRank.rank_upper",
    "QECLang.BinaryRank.rank_lower", "QECLang.BinaryRank.composite",
    "QECLang.BinaryRank.rank_certificate", "QECLang.BinaryRank.check_iff",
    "QECLang.BinaryRank.check_sound", "QECLang.BinaryRank.readMat_shape",
    "QECLang.BinaryRank.checkRaw_sound", "QECLang.BinaryRank.checkRaw_shapes",
    "QECLang.BinaryRank.checkRaw_rank",
    "QECLang.RankFixtures.accepted", "QECLang.RankFixtures.asymmetric",
    "QECLang.RankFixtures.emptyAccepted", "QECLang.RankFixtures.zeroRank",
    "QECLang.RankFixtures.duplicateAccepted", "QECLang.RankFixtures.duplicateRank",
    "QECLang.RankFixtures.fixtures",
}


def audit_dependencies(declarations, output):
    """Require a result for each named theorem and permit at most propext."""
    names = re.findall(r"^#print axioms ([A-Za-z_][A-Za-z_0-9.]*)\s*$", declarations, re.MULTILINE)
    if len(set(names)) != len(names) or not _REQUIRED_THEOREMS.issubset(names):
        raise ValueError("missing or duplicate required theorem in formal/Audit.lean")
    reported = set()
    for line in output.splitlines():
        match = re.fullmatch(r"'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])",
                             line.strip())
        if not match:
            continue
        name, dependencies = match.groups()
        if name in reported or dependencies not in (None, "", "propext"):
            raise ValueError(f"unexpected or repeated axiom report for {name}")
        reported.add(name)
    if reported != set(names):
        raise ValueError("Lean output and declared audit theorems differ")


def main():
    project = Path(__file__).resolve().parents[1] / "formal"
    for source in project.rglob("*.lean"):
        if ".lake" in source.parts:
            continue
        if re.search(r"\b(?:sorry|admit|axiom|unsafe)\b", source.read_text()):
            raise SystemExit(f"Untrusted declaration or proof placeholder in {source.name}")
    subprocess.run(["lake", "build"], cwd=project, check=True)
    subprocess.run(["lake", "exe", "certificate_fixtures"], cwd=project, check=True)
    audit = subprocess.run(["lake", "env", "lean", "Audit.lean"], cwd=project,
                           check=True, capture_output=True, text=True)
    print(audit.stdout, end="")
    try:
        audit_dependencies((project / "Audit.lean").read_text(), audit.stdout)
    except ValueError as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
