import QECLang.Coverage

namespace QECLang.Coverage

/-- Total load on the leading column and the remaining priced checks. -/
def leading : Demands (n+1) → Nat
  | [] => 0
  | (.cons bit _, w) :: rows => (if bit then w else 0) + leading rows

def dropColumn : Demands (n+1) → Demands n
  | [] => []
  | (.cons _ tail, w) :: rows => (tail, w) :: dropColumn rows

theorem paid_first (rows : Demands (n+1)) :
    paid (.cons true (zero n)) rows = leading rows := by
  induction rows with
  | nil => rfl
  | cons item rest ih =>
    obtain ⟨row, price⟩ := item
    cases row with
    | cons bit tail =>
      cases bit <;> simp [paid, leading, dot, dot_zero, ih]

theorem paid_tail (rows : Demands (n+1)) (site : Bits n) :
    paid (.cons false site) rows = paid site (dropColumn rows) := by
  induction rows with
  | nil => rfl
  | cons item rest ih =>
    obtain ⟨row, price⟩ := item
    cases row with
    | cons bit tail =>
      simp [paid, dropColumn, dot, ih]

/-- Scan the columns once, skipping the capacity constraint at forbidden sites. -/
def capacityScan (cap : Nat) : {n : Nat} → Bits n → Demands n → Bool
  | _, .nil, _ => true
  | _, .cons bit allowed, rows =>
    (!bit || decide (leading rows ≤ cap)) && capacityScan cap allowed (dropColumn rows)

theorem capacityScan_sound {rows : Demands n} {allowed : Bits n} {cap : Nat}
    (checked : capacityScan cap allowed rows = true) : Capacity rows allowed cap := by
  induction allowed with
  | nil =>
    intro site unit _
    cases site
    cases unit
  | cons bit tail ih =>
    intro site unit sub
    rw [capacityScan] at checked
    obtain ⟨head, rest⟩ := Bool.and_eq_true_iff.mp checked
    cases site with
    | cons selected more =>
      obtain ⟨first, next⟩ := sub
      cases selected with
      | false =>
        rw [paid_tail]
        exact ih rest more (by simpa [weight] using unit) next
      | true =>
        have empty : weight more = 0 := Nat.add_left_cancel (show 1 + weight more = 1 + 0 from unit)
        rw [(weight_eq_zero_iff more).mp empty, paid_first]
        rw [first rfl] at head
        exact of_decide_eq_true head

end QECLang.Coverage
