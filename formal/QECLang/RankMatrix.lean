import QECLang.RankSpan

namespace QECLang.BinaryRank

/-- The row width is fixed, and the number of rows is indexed. -/
inductive Rows (n : Nat) : Nat → Type where
  | nil : Rows n 0
  | cons : Bits n → Rows n m → Rows n (m+1)
  deriving DecidableEq

abbrev Mat (m n : Nat) := Rows n m

def rows : Mat m n → List (Bits n)
  | .nil => []
  | .cons x xs => x :: rows xs

def rank (A : Mat m n) : Nat := rowRank (rows A)

/-- Multiply a row of coefficients by the ordered rows of A over GF(2). -/
def act : Bits m → Mat m n → Bits n
  | .nil, .nil => zero n
  | .cons b c, .cons x xs => if b then xor x (act c xs) else act c xs

def mul : Mat m r → Mat r n → Mat m n
  | .nil, _ => .nil
  | .cons x xs, B => .cons (act x B) (mul xs B)

private def pad : Mat m n → Mat m (n+1)
  | .nil => .nil
  | .cons x xs => .cons (.cons false x) (pad xs)

def ident : (r : Nat) → Mat r r
  | 0 => .nil
  | r+1 => .cons (.cons true (zero r)) (pad (ident r))

theorem act_zero (A : Mat m n) : act (zero m) A = zero n := by
  induction A with
  | nil => rfl
  | cons x xs ih => exact ih

private theorem act_pad (c : Bits m) (A : Mat m n) :
    act c (pad A) = .cons false (act c A) := by
  induction A with
  | nil => cases c; rfl
  | cons x xs ih =>
    cases c with
    | cons b c => cases b <;> simp [act, pad, ih, xor]

theorem act_ident (c : Bits r) : act c (ident r) = c := by
  induction c with
  | nil => rfl
  | cons b c ih => cases b <;> simp [act, ident, act_pad, ih, xor]

theorem act_xor (c d : Bits m) (A : Mat m n) :
    act (xor c d) A = xor (act c A) (act d A) := by
  induction A with
  | nil => cases c; cases d; simp [act, xor]
  | cons x xs ih =>
    cases c with
    | cons a c =>
      cases d with
      | cons b d =>
        cases a <;> cases b <;> simp [xor, act, ih]
        · rw [← xor_assoc, xor_comm x, xor_assoc]
        · rw [xor_assoc]
        · rw [← xor_assoc, xor_comm x (act c xs), xor_cancel_right]

theorem act_mul (c : Bits m) (A : Mat m r) (B : Mat r n) :
    act c (mul A B) = act (act c A) B := by
  induction A with
  | nil => cases c; exact (act_zero B).symm
  | cons x xs ih =>
    cases c with
    | cons b c => cases b <;> simp [act, mul, ih, act_xor]

theorem mul_assoc (A : Mat m r) (B : Mat r n) (C : Mat n k) :
    mul (mul A B) C = mul A (mul B C) := by
  induction A with
  | nil => rfl
  | cons x xs ih => simp [mul, ih, act_mul]

theorem mul_ident (A : Mat m n) : mul A (ident n) = A := by
  induction A with
  | nil => rfl
  | cons x xs ih => simp [mul, act_ident, ih]

theorem act_in_span (c : Bits m) (A : Mat m n) : InSpan (rows A) (act c A) := by
  induction A with
  | nil => cases c; exact .zero
  | cons x xs ih =>
    cases c with
    | cons b c =>
      have tail := extendSpan x (ih c)
      cases b
      · exact tail
      · exact .add List.mem_cons_self tail

private theorem row_coeff (A : Mat m n) (y : Bits n) (h : y ∈ rows A) :
    ∃ c, act c A = y := by
  induction A with
  | nil => cases h
  | @cons m x xs ih =>
    rcases List.mem_cons.mp h with head | tail
    · exact ⟨.cons true (zero m), by simp [act, act_zero, head]⟩
    · obtain ⟨c, hc⟩ := ih tail
      exact ⟨.cons false c, hc⟩

theorem span_iff_coeff (A : Mat m n) (v : Bits n) :
    InSpan (rows A) v ↔ ∃ c, act c A = v := by
  constructor
  · intro h
    induction h with
    | zero => exact ⟨zero m, act_zero A⟩
    | add hy _ ih =>
      obtain ⟨b, hb⟩ := row_coeff A _ hy
      obtain ⟨c, hc⟩ := ih
      exact ⟨xor b c, by rw [act_xor, hb, hc]⟩
  · rintro ⟨c, rfl⟩
    exact act_in_span c A

/-- Every row combination of A factors through an r-bit coefficient word. -/
theorem rank_upper {A : Mat m n} {U : Mat m r} {V : Mat r n}
    (factor : A = mul U V) : rank A ≤ r := by
  have cover : ∀ x ∈ elements (rows A), x ∈ (allBits r).map (fun y => act y V) := by
    intro x hx
    obtain ⟨c, hc⟩ := (span_iff_coeff A x).mp ((mem_elements _ _).mp hx)
    rw [factor, act_mul] at hc
    rw [← hc]
    exact imageMem (fun y => act y V) (allBits_complete (act c U))
  have count := length_le_cover (elements_unique _) cover
  rw [elements_size, List.length_map, allBits_size] at count
  exact pow2_reflect count

/-- Sending the row span of A through Z reaches every r-bit word. -/
theorem rank_lower {A : Mat m n} {W : Mat r m} {Z : Mat n r}
    (retract : mul (mul W A) Z = ident r) : r ≤ rank A := by
  have cover : ∀ y ∈ allBits r, y ∈ (elements (rows A)).map (fun x => act x Z) := by
    intro y _
    have hy : act (act (act y W) A) Z = y := by
      rw [← act_mul y W A, ← act_mul, retract, act_ident]
    have hx := (mem_elements _ _).mpr (act_in_span (act y W) A)
    exact hy ▸ imageMem (fun x => act x Z) hx
  have count := length_le_cover (allBits_unique r) cover
  rw [allBits_size, List.length_map, elements_size] at count
  exact pow2_reflect count

theorem composite {A : Mat m n} {U : Mat m r} {V : Mat r n} {W : Mat r m} {Z : Mat n r}
    (factor : A = mul U V) (left : mul W U = ident r) (right : mul V Z = ident r) :
    mul (mul W A) Z = ident r := by
  rw [factor, ← mul_assoc W U V, mul_assoc, left, right, mul_ident]

theorem rank_certificate {A : Mat m n} {U : Mat m r} {V : Mat r n} {W : Mat r m} {Z : Mat n r}
    (factor : A = mul U V) (left : mul W U = ident r) (right : mul V Z = ident r) :
    rank A = r :=
  Nat.le_antisymm (rank_upper factor) (rank_lower (composite factor left right))

end QECLang.BinaryRank
