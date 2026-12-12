import QECLang.ExclusionChecker
import QECLang.MinimalSupport

namespace QECLang

def ones : (n : Nat) → Bits n
  | 0 => .nil
  | n + 1 => .cons true (ones n)

theorem supportSubset_ones (value : Bits n) : SupportSubset value (ones n) := by
  induction value with
  | nil => trivial
  | cons bit tail ih => exact ⟨fun _ => rfl, ih⟩

/-- Starting from even, each additional occupied site flips the parity. -/
def weightParity : Nat → Bool
  | 0 => false
  | w + 1 => !(weightParity w)

theorem dot_ones (value : Bits n) : dot (ones n) value = weightParity (weight value) := by
  induction value with
  | nil => rfl
  | cons bit tail ih =>
    cases bit <;> simp [ones, dot, weight, ih]
    rw [Nat.add_comm 1, weightParity, Bool.not_not]

/-- A row combination equal to the all-ones vector determines the parity of every
word in a fixed syndrome class. -/
theorem weight_parity_of_same_syndrome {rows : List (Bits n)} {a b : Bits n}
    (same : syndrome rows a = syndrome rows b) (span : InSpan rows (ones n)) :
    weightParity (weight a) = weightParity (weight b) := by
  have closed := (same_syndrome_iff_orthogonal_xor rows a b).mp same
  have even := span_pairs_zero closed span
  rw [dot_xor_right, dot_ones, dot_ones] at even
  cases ha : weightParity (weight a) <;> cases hb : weightParity (weight b) <;>
    rw [ha, hb] at even <;> cases even <;> rfl

theorem weight_ne_succ_of_same_syndrome {rows : List (Bits n)} {a b : Bits n}
    (same : syndrome rows a = syndrome rows b) (span : InSpan rows (ones n)) :
    weight a ≠ weight b + 1 := by
  intro consecutive
  have parity := weight_parity_of_same_syndrome same span
  rw [consecutive, weightParity] at parity
  cases h : weightParity (weight b) <;> rw [h] at parity <;> cases parity

end QECLang
