import QECLang.MinimumCorrection

namespace QECLang.Coverage

/-- Bilinear incidence sum for priced checks and charged singleton sites. -/
def incidence (right : Demands n) : Demands n → Nat
  | [] => 0
  | (row, w) :: rows => w * paid row right + incidence right rows

private theorem incidence_cons (left right : Demands n) (site : Bits n) (w : Nat) :
    incidence ((site, w) :: right) left = w * paid site left + incidence right left := by
  induction left with
  | nil => simp [incidence, paid]
  | cons entry rows ih =>
    obtain ⟨row, p⟩ := entry
    rw [incidence, paid, ih, paid, incidence, dot_comm row site, Nat.mul_add, Nat.mul_add w]
    rw [Nat.add_add_add_comm]
    cases dot site row <;> simp [Nat.mul_comm p w]

theorem incidence_exchange (left right : Demands n) :
    incidence left right = incidence right left := by
  induction left with
  | nil =>
    induction right with
    | nil => rfl
    | cons entry rows ih =>
      cases entry
      simp [incidence, paid] at ih ⊢
      exact ih
  | cons entry rows ih =>
    obtain ⟨row, p⟩ := entry
    rw [incidence_cons, ih, incidence]

private theorem incidence_lower (rows sites : Demands n) (c : Nat)
    (covered : ∀ entry ∈ rows, 0 < entry.2 → c ≤ paid entry.1 sites) :
    c * price rows ≤ incidence sites rows := by
  induction rows with
  | nil => simp [price, incidence]
  | cons item rows ih =>
    obtain ⟨row, w⟩ := item
    rw [price, Nat.mul_add, incidence]
    have tail := ih (fun entry member => covered entry (List.mem_cons_of_mem _ member))
    apply Nat.add_le_add _ tail
    rw [Nat.mul_comm c]
    cases w with
    | zero => simp
    | succ w => exact Nat.mul_le_mul_left _ (covered _ List.mem_cons_self (Nat.succ_pos _))

private theorem incidence_upper (rows sites : Demands n) (b : Nat)
    (columns : ∀ entry ∈ sites, weight entry.1 = 1)
    (bound : Capacity rows (ones n) b) :
    incidence rows sites ≤ price sites * b := by
  induction sites with
  | nil => simp [price, incidence]
  | cons entry sites ih =>
    obtain ⟨site, w⟩ := entry
    rw [price, Nat.add_mul, incidence]
    have head := bound site (columns _ List.mem_cons_self) (supportSubset_ones site)
    have tail := ih (fun item member => columns item (List.mem_cons_of_mem _ member))
    exact Nat.add_le_add (Nat.mul_le_mul_left w head) tail

/-- If each positively priced row costs at least c units in a fractional
site cover, all row prices together have value at most radius times b. -/
theorem price_obstruction {rows sites : Demands n} {b c radius : Nat}
    (positive : 0 < c)
    (covered : ∀ entry ∈ rows, 0 < entry.2 → c ≤ paid entry.1 sites)
    (columns : ∀ entry ∈ sites, weight entry.1 = 1)
    (bound : Capacity rows (ones n) b)
    (total : price sites ≤ c * radius) :
    price rows ≤ radius * b := by
  apply Nat.le_of_mul_le_mul_left _ positive
  calc
    c * price rows ≤ incidence sites rows := incidence_lower rows sites c covered
    _ = incidence rows sites := incidence_exchange _ _
    _ ≤ price sites * b := incidence_upper rows sites b columns bound
    _ ≤ c * radius * b := Nat.mul_le_mul_right _ total
    _ = c * (radius * b) := Nat.mul_assoc _ _ _

private theorem paid_le_price (value : Bits n) (rows : Demands n) :
    paid value rows ≤ price rows := by
  induction rows with
  | nil => exact Nat.le_refl _
  | cons item rest ih =>
    obtain ⟨row, w⟩ := item
    rw [paid, price]
    apply Nat.add_le_add _ ih
    cases dot value row <;> simp

/-- This obstruction rules out the stated price test, with no assertion
about the existence of a lighter binary correction. -/
theorem impossible_gap {rows sites : Demands n} {b c radius margin : Nat}
    {candidate : Bits n}
    (positive : 0 < c)
    (covered : ∀ entry ∈ rows, 0 < entry.2 → c ≤ paid entry.1 sites)
    (columns : ∀ entry ∈ sites, weight entry.1 = 1)
    (bound : Capacity rows (ones n) b)
    (total : price sites ≤ c * radius)
    (budget : radius + margin ≤ weight candidate) :
    ¬ Minimum.checkGap rows candidate b margin = true := by
  intro ok
  have strict : weight candidate * b < paid candidate rows + margin * b := of_decide_eq_true ok
  have obstruction := price_obstruction positive covered columns bound total
  have capped := Nat.le_trans (paid_le_price candidate rows) obstruction
  have upper := Nat.add_le_add capped (Nat.le_refl (margin * b))
  rw [← Nat.add_mul] at upper
  exact Nat.not_lt_of_ge (Nat.le_trans upper (Nat.mul_le_mul_right _ budget)) strict

end QECLang.Coverage
