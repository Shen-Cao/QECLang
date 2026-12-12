import QECLang.CoverageDuality
import QECLang.RedundantMinimum

namespace QECLang.PriceSeparation
open Coverage Minimum

private def row (a b c d : Bool) : Bits 4 := .cons a (.cons b (.cons c (.cons d .nil)))

/-- The first four checks each miss one site. The fifth checks the first two. -/
def original : List (Bits 4) :=
  [row false true true true, row true false true true,
   row true true false true, row true true true false, row true true false false]

def candidate := ones 4
def target := [true, true, true, true, false]

private def charges : Demands 4 :=
  [(row false false true false, 1), (row false false false true, 1)]

def AllowedRow (r : Bits 4) : Prop :=
  dot r candidate = true ∧
  (r ∈ original ∨ ∃ a ∈ original, ∃ b ∈ original, r = xor a b)

theorem charge_positive {r : Bits 4} (h : AllowedRow r) : 1 ≤ paid r charges := by
  have single : ∀ a ∈ original, dot a candidate = true → 1 ≤ paid a charges := by decide
  have pair : ∀ a ∈ original, ∀ b ∈ original,
      dot (xor a b) candidate = true → 1 ≤ paid (xor a b) charges := by decide
  obtain ⟨violated, originalRow | added⟩ := h
  · exact single r originalRow violated
  · obtain ⟨a, ha, b, hb, equality⟩ := added
    subst r
    exact pair a ha b hb violated

/-- Any supported price list, even with repetitions and the parity margin, fails. -/
theorem obstructed {rows : Demands 4} {cap margin : Nat} (small : margin ≤ 2)
    (supported : ∀ entry ∈ rows, 0 < entry.2 → AllowedRow entry.1)
    (bounded : Capacity rows (ones 4) cap) :
    ¬ checkGap rows candidate cap margin = true := by
  exact impossible_gap (sites := charges) (c := 1) (radius := 2) (by decide)
    (fun item member positive => charge_positive (supported item member positive))
    (by decide) bounded (by decide) (Nat.add_le_add_left small 2)

private def triples := [[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]]
private def priced : Demands 4 :=
  original.map (fun r => (r, 0)) ++
    [(row false false false true, 1), (row false false true false, 1),
     (row false true false false, 1), (row true false false false, 1)]

def accepted :=
  checkRedundant original triples priced target (target ++ [true, true, true, true]) candidate 1 none

theorem minimum : IsMinimum original target candidate :=
  checkRedundant_sound (show accepted = true by decide)

theorem weight_four : weight candidate = 4 := by decide

end QECLang.PriceSeparation
