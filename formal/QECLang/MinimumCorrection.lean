import QECLang.CoverageChecker
import QECLang.SyndromeParity

namespace QECLang.Minimum
open Coverage

def checks (rows : Demands n) : List (Bits n) := rows.map Prod.fst

/-- Payment is a function of the syndrome, including for zero-priced rows. -/
theorem paid_eq {a b : Bits n} {rows : Demands n}
    (same : syndrome (checks rows) a = syndrome (checks rows) b) :
    paid a rows = paid b rows := by
  induction rows with
  | nil => rfl
  | cons item rest ih =>
    obtain ⟨row, price⟩ := item
    change (dot row a :: syndrome (checks rest) a) = (dot row b :: syndrome (checks rest) b) at same
    obtain ⟨head, tail⟩ := List.cons.inj same
    rw [paid, paid, dot_comm a row, dot_comm b row, head, ih tail]

def checkGap (rows : Demands n) (candidate : Bits n) (cap : Nat) (margin : Nat) : Bool :=
  decide (weight candidate * cap < paid candidate rows + margin * cap)

/-- The optional indices exhibit the all-ones word as a sum of check rows. -/
def checkMinimum (rows : Demands n) (target : List Bool) (candidate : Bits n)
    (cap : Nat) (parity : Option (List Nat)) : Bool :=
  decide (syndrome (checks rows) candidate = target) &&
  (checkCapacity rows (ones n) cap &&
    match parity with
    | none => checkGap rows candidate cap 1
    | some indices =>
      decide (evalGenerators (checks rows) indices = some (ones n)) &&
      checkGap rows candidate cap 2)

def IsMinimum (matrix : List (Bits n)) (target : List Bool) (candidate : Bits n) : Prop :=
  syndrome matrix candidate = target ∧
  ∀ other, syndrome matrix other = target → weight candidate ≤ weight other

theorem gap_excludes {rows : Demands n} {candidate other : Bits n} {cap margin : Nat}
    (capacity : Capacity rows (ones n) cap)
    (same : syndrome (checks rows) candidate = syndrome (checks rows) other)
    (gap : checkGap rows candidate cap margin = true) :
    ¬ weight other + margin ≤ weight candidate := by
  intro cheaper
  have higher : weight candidate * cap < paid candidate rows + margin * cap :=
    of_decide_eq_true gap
  rw [paid_eq same] at higher
  have bound := paid_le capacity other (supportSubset_ones other) (weight other) (Nat.le_refl _)
  have covered := Nat.add_le_add bound (Nat.le_refl (margin * cap))
  rw [← Nat.add_mul] at covered
  exact Nat.not_lt_of_ge (Nat.le_trans covered (Nat.mul_le_mul_right cap cheaper)) higher

/-- The result is a global minimum on the entire binary syndrome fiber. -/
theorem checkMinimum_sound {rows : Demands n} {target : List Bool} {candidate : Bits n}
    {cap : Nat} {parity : Option (List Nat)}
    (accepted : checkMinimum rows target candidate cap parity = true) :
    IsMinimum (checks rows) target candidate := by
  obtain ⟨matchTarget, rest⟩ := Bool.and_eq_true_iff.mp accepted
  have achieved : syndrome (checks rows) candidate = target := of_decide_eq_true matchTarget
  obtain ⟨columnTest, gap⟩ := Bool.and_eq_true_iff.mp rest
  have capacity := checkCapacity_sound columnTest
  refine ⟨achieved, ?_⟩
  intro other observed
  have same := achieved.trans observed.symm
  apply Nat.le_of_not_lt
  intro cheaper
  cases parity with
  | none => exact gap_excludes capacity same gap (Nat.succ_le_of_lt cheaper)
  | some indices =>
    obtain ⟨combination, strict⟩ := Bool.and_eq_true_iff.mp gap
    have span : InSpan (checks rows) (ones n) :=
      evalGenerators_sound (indices := indices) (of_decide_eq_true combination)
    have unequal := weight_ne_succ_of_same_syndrome same span
    have stronger := Nat.lt_of_le_of_ne (Nat.succ_le_of_lt cheaper) (Ne.symm unequal)
    exact gap_excludes capacity same strict (Nat.succ_le_of_lt stronger)

end QECLang.Minimum
