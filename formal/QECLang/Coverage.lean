import QECLang.CoverageSites

namespace QECLang.Coverage

/-- Each supplied check has residual syndrome one and a natural-number price. -/
abbrev Demands (n : Nat) := List (Bits n × Nat)

def price : Demands n → Nat
  | [] => 0
  | (_, w) :: rows => w + price rows

/-- Sum of prices of the checks hit an odd number of times. -/
def paid (value : Bits n) : Demands n → Nat
  | [] => 0
  | (row, w) :: rows => (if dot value row then w else 0) + paid value rows

def Satisfies (value : Bits n) (rows : Demands n) : Prop :=
  ∀ entry ∈ rows, dot value entry.1 = true

theorem paid_zero (rows : Demands n) : paid (zero n) rows = 0 := by
  induction rows with
  | nil => rfl
  | cons entry rest ih =>
    cases entry
    simp [paid, dot_zero, ih]

theorem paid_of_satisfies {value : Bits n} {rows : Demands n} (h : Satisfies value rows) :
    paid value rows = price rows := by
  induction rows with
  | nil => rfl
  | cons entry rest ih =>
    obtain ⟨row, w⟩ := entry
    have head : dot value row = true := h _ List.mem_cons_self
    have tail : Satisfies value rest := fun item hitem => h _ (List.mem_cons_of_mem _ hitem)
    simp [paid, price, head, ih tail]

theorem paid_xor_le (a b : Bits n) (rows : Demands n) :
    paid (xor a b) rows ≤ paid a rows + paid b rows := by
  induction rows with
  | nil => exact Nat.le_refl _
  | cons entry rest ih =>
    obtain ⟨row, w⟩ := entry
    have head : (if dot (xor a b) row then w else 0) ≤
        (if dot a row then w else 0) + (if dot b row then w else 0) := by
      rw [dot_xor]
      cases dot a row <;> cases dot b row <;> simp
    simpa only [paid, Nat.add_add_add_comm (if dot a row then w else 0)
      (if dot b row then w else 0) (paid a rest)] using Nat.add_le_add head ih

def Capacity (rows : Demands n) (allowed : Bits n) (cap : Nat) : Prop :=
  ∀ site, weight site = 1 → SupportSubset site allowed → paid site rows ≤ cap

/-- Each occupied site can pay at most cap. The charge of their XOR is subadditive. -/
theorem paid_le {rows : Demands n} {allowed : Bits n} {cap : Nat}
    (valid : Capacity rows allowed cap) (value : Bits n)
    (sub : SupportSubset value allowed) (radius : Nat) (hw : weight value ≤ radius) :
    paid value rows ≤ radius * cap := by
  induction radius generalizing value with
  | zero =>
    have hz := (weight_eq_zero_iff value).mp (Nat.eq_zero_of_le_zero hw)
    rw [hz, paid_zero]
    exact Nat.zero_le _
  | succ radius ih =>
    by_cases hz : value = zero n
    · rw [hz, paid_zero]
      exact Nat.zero_le _
    obtain ⟨site, unit, contained⟩ := oneSite_of_nonzero hz
    have smaller : weight (xor value site) ≤ radius := by
      have bound := weight_xor_of_supportSubset contained
      rw [unit] at bound
      exact Nat.le_of_succ_le_succ (Nat.le_trans (Nat.le_of_eq bound) hw)
    have tail := ih (xor value site) (supportSubset_trans (xor_subset_of_subset contained) sub) smaller
    have first := valid site unit (supportSubset_trans contained sub)
    have bound := paid_xor_le (xor value site) site rows
    rw [xor_cancel_right] at bound
    rw [Nat.succ_mul]
    exact Nat.le_trans bound (Nat.add_le_add tail first)

/-- A required site has a known payment. Bound only the remaining sites by cap. -/
theorem paid_le_child {rows : Demands n} {allowed site : Bits n} {cap : Nat}
    (valid : Capacity rows allowed cap) (value : Bits n) (sub : SupportSubset value allowed)
    (radius : Nat) (hw : weight value ≤ radius) (unit : weight site = 1)
    (contained : SupportSubset site value) :
    paid value rows ≤ (radius - 1) * cap + paid site rows := by
  have split := weight_xor_of_supportSubset contained
  rw [unit] at split
  have smaller := Nat.sub_le_sub_right (Nat.le_trans (Nat.le_of_eq split) hw) 1
  rw [Nat.add_sub_cancel] at smaller
  have tail := paid_le valid (xor value site)
    (supportSubset_trans (xor_subset_of_subset contained) sub) (radius - 1) smaller
  have bound := paid_xor_le (xor value site) site rows
  rw [xor_cancel_right] at bound
  exact Nat.le_trans bound (Nat.add_le_add tail (Nat.le_refl _))

end QECLang.Coverage
