import QECLang.MinimumCorrection

namespace QECLang.Minimum
open Coverage

/-- Appending linear combinations of checks preserves equality of syndromes. -/
theorem same_syndrome_append {original extras : List (Bits n)} {a b : Bits n}
    (span : ∀ row ∈ extras, InSpan original row)
    (same : syndrome original a = syndrome original b) :
    syndrome (original ++ extras) a = syndrome (original ++ extras) b := by
  have closed := (same_syndrome_iff_orthogonal_xor original a b).mp same
  apply (same_syndrome_iff_orthogonal_xor _ a b).mpr
  intro row present
  rcases List.mem_append.mp present with first | added
  · exact closed row first
  · exact span_pairs_zero closed (span row added)

/-- Bind each added check to an explicit XOR of the original ordered rows. -/
def checkRedundant (original : List (Bits n)) (combinations : List (List Nat))
    (priced : Demands n) (target extendedTarget : List Bool) (candidate : Bits n)
    (cap : Nat) (parity : Option (List Nat)) : Bool :=
  match evalMemberships original combinations with
  | none => false
  | some extras =>
    decide (checks priced = original ++ extras) &&
    (decide (syndrome original candidate = target) &&
     checkMinimum priced extendedTarget candidate cap parity)

/-- The candidate is optimal for the original measured syndrome. -/
theorem checkRedundant_sound {original : List (Bits n)} {combinations : List (List Nat)}
    {priced : Demands n} {target extendedTarget : List Bool} {candidate : Bits n}
    {cap : Nat} {parity : Option (List Nat)}
    (accepted : checkRedundant original combinations priced target extendedTarget candidate cap parity = true) :
    IsMinimum original target candidate := by
  unfold checkRedundant at accepted
  cases parsed : evalMemberships original combinations with
  | none =>
    rw [parsed] at accepted
    cases accepted
  | some extras =>
    rw [parsed] at accepted
    obtain ⟨binding, rest⟩ := Bool.and_eq_true_iff.mp accepted
    obtain ⟨observed, valid⟩ := Bool.and_eq_true_iff.mp rest
    have rows : checks priced = original ++ extras := of_decide_eq_true binding
    have achieved : syndrome original candidate = target := of_decide_eq_true observed
    have minimum := checkMinimum_sound valid
    refine ⟨achieved, ?_⟩
    intro other feasible
    apply minimum.2 other
    apply Eq.trans _ minimum.1
    rw [rows]
    exact same_syndrome_append (evalMemberships_sound parsed) (feasible.trans achieved.symm)

end QECLang.Minimum
