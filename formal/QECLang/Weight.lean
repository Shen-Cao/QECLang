import QECLang.Parity

namespace QECLang

@[simp] theorem xor_zero (a : Bits n) : xor a (zero n) = a := by
  induction a with
  | nil => rfl
  | cons bit tail ih => cases bit <;> simp [xor, zero, ih]

@[simp] theorem xor_zero_left (a : Bits n) : xor (zero n) a = a := by
  induction a with
  | nil => rfl
  | cons bit tail ih => cases bit <;> simp [xor, zero, ih]

theorem xor_comm (a b : Bits n) : xor a b = xor b a := by
  induction a with
  | nil => cases b; rfl
  | cons x xs ih =>
    cases b with
    | cons y ys => simp [xor, ih, Bool.xor_comm]

theorem xor_assoc (a b c : Bits n) : xor (xor a b) c = xor a (xor b c) := by
  induction a with
  | nil => cases b; cases c; rfl
  | cons x xs ih =>
    cases b with
    | cons y ys =>
      cases c with
      | cons z zs => simp [xor, ih]

@[simp] theorem xor_self (a : Bits n) : xor a a = zero n := by
  induction a with
  | nil => rfl
  | cons bit tail ih => simp [xor, zero, ih]

@[simp] theorem xor_cancel_right (a b : Bits n) : xor (xor a b) b = a := by
  rw [xor_assoc, xor_self, xor_zero]

@[simp] theorem xor_cancel_left (a b : Bits n) : xor a (xor a b) = b := by
  rw [← xor_assoc, xor_self, xor_zero_left]

theorem xor_pair_cancel (a b r : Bits n) :
    xor (xor a r) (xor b r) = xor a b := by
  rw [xor_assoc, ← xor_assoc r b r, xor_comm r b, xor_cancel_right]

theorem span_xor {rows : List (Bits n)} {a b : Bits n}
    (ha : InSpan rows a) (hb : InSpan rows b) : InSpan rows (xor a b) := by
  induction ha with
  | zero => simpa using hb
  | add hrow _ ih =>
    rw [xor_assoc]
    exact InSpan.add hrow ih

theorem span_xor_cancel_left {rows : List (Bits n)} {a b : Bits n}
    (ha : InSpan rows a) (hab : InSpan rows (xor a b)) : InSpan rows b := by
  have combined := span_xor ha hab
  simpa using combined

theorem span_xor_cancel_right {rows : List (Bits n)} {a b : Bits n}
    (hb : InSpan rows b) (hab : InSpan rows (xor a b)) : InSpan rows a := by
  have combined := span_xor hab hb
  simpa using combined

theorem span_xor_iff_left {rows : List (Bits n)} {a b : Bits n}
    (ha : InSpan rows a) : InSpan rows (xor a b) ↔ InSpan rows b := by
  exact ⟨span_xor_cancel_left ha, span_xor ha⟩

theorem dot_comm (a b : Bits n) : dot a b = dot b a := by
  induction a with
  | nil => cases b; rfl
  | cons x xs ih =>
    cases b with
    | cons y ys =>
      change ((x && y) ^^ dot xs ys) = ((y && x) ^^ dot ys xs)
      rw [ih]
      cases x <;> cases y <;> rfl

theorem dot_xor_right (d a b : Bits n) :
    dot d (xor a b) = (dot d a ^^ dot d b) := by
  rw [dot_comm d (xor a b), dot_xor, dot_comm a d, dot_comm b d]

theorem orthogonal_zero (rows : List (Bits n)) : Orthogonal rows (zero n) := by
  intro row _
  rw [dot_comm, dot_zero]

theorem orthogonal_xor {rows : List (Bits n)} {a b : Bits n}
    (ha : Orthogonal rows a) (hb : Orthogonal rows b) : Orthogonal rows (xor a b) := by
  intro row hrow
  rw [dot_xor_right, ha row hrow, hb row hrow]
  rfl

/-- Physical Hamming weight counts the true coordinates of a typed bit vector. -/
def weight : Bits n → Nat
  | .nil => 0
  | .cons bit tail => (if bit then 1 else 0) + weight tail

@[simp] theorem weight_zero (n : Nat) : weight (zero n) = 0 := by
  induction n with
  | zero => rfl
  | succ n ih => simp [zero, weight, ih]

theorem weight_eq_zero_iff (a : Bits n) : weight a = 0 ↔ a = zero n := by
  induction a with
  | nil => simp [weight, zero]
  | cons bit tail ih => cases bit <;> simp [weight, zero, ih]

theorem weight_le_width (a : Bits n) : weight a ≤ n := by
  induction a with
  | nil => exact Nat.le_refl 0
  | cons bit tail ih =>
    cases bit with
    | false => simpa [weight] using Nat.le_trans ih (Nat.le_succ _)
    | true => simpa [weight, Nat.add_comm] using Nat.succ_le_succ ih

theorem weight_xor_le (a b : Bits n) : weight (xor a b) ≤ weight a + weight b := by
  induction a with
  | nil => cases b; simp [weight, xor]
  | cons x xs ih =>
    cases b with
    | cons y ys =>
      have h := ih ys
      cases x <;> cases y
      · simpa [weight, xor] using h
      · simpa [weight, xor, Nat.add_assoc, Nat.add_left_comm, Nat.add_comm]
          using Nat.add_le_add_left h 1
      · simpa [weight, xor, Nat.add_assoc] using Nat.add_le_add_left h 1
      · simpa [weight, xor] using Nat.le_trans h
          (Nat.add_le_add (Nat.le_add_left _ 1) (Nat.le_add_left _ 1))

/-- Construct a split by assigning occupied coordinates to q until its
allowance is exhausted, then to p. No abstract splitting hypothesis is used. -/
theorem weight_split (e : Bits n) (a b : Nat) (h : weight e ≤ a + b) :
    ∃ p q : Bits n, xor p q = e ∧ weight p ≤ b ∧ weight q ≤ a := by
  induction e generalizing a b with
  | nil => exact ⟨.nil, .nil, rfl, Nat.zero_le _, Nat.zero_le _⟩
  | cons bit tail ih =>
    cases bit with
    | false =>
      have ht : weight tail ≤ a + b := by simpa [weight] using h
      obtain ⟨p, q, hpq, hp, hq⟩ := ih a b ht
      refine ⟨.cons false p, .cons false q, ?_, ?_, ?_⟩
      · simpa [xor] using congrArg (Bits.cons false) hpq
      · simpa [weight] using hp
      · simpa [weight] using hq
    | true =>
      cases a with
      | zero =>
        cases b with
        | zero => simp [weight] at h
        | succ b =>
          have ht : weight tail ≤ 0 + b := by
            apply Nat.le_of_succ_le_succ
            simpa [weight, Nat.add_comm] using h
          obtain ⟨p, q, hpq, hp, hq⟩ := ih 0 b ht
          refine ⟨.cons true p, .cons false q, ?_, ?_, ?_⟩
          · simpa [xor] using congrArg (Bits.cons true) hpq
          · simpa [weight, Nat.add_comm] using Nat.succ_le_succ hp
          · simpa [weight] using hq
      | succ a =>
        have ht : weight tail ≤ a + b := by
          apply Nat.le_of_succ_le_succ
          simpa [weight, Nat.add_assoc, Nat.add_left_comm, Nat.add_comm] using h
        obtain ⟨p, q, hpq, hp, hq⟩ := ih a b ht
        refine ⟨.cons false p, .cons true q, ?_, ?_, ?_⟩
        · simpa [xor] using congrArg (Bits.cons true) hpq
        · simpa [weight] using hp
        · simpa [weight, Nat.add_comm] using Nat.succ_le_succ hq

/-- Syndrome coordinates retain the supplied opposite-check row order. -/
def syndrome (rows : List (Bits n)) (value : Bits n) : List Bool :=
  rows.map (fun row => dot row value)

theorem orthogonal_cons (row : Bits n) (rows : List (Bits n)) (value : Bits n) :
    Orthogonal (row :: rows) value ↔ dot row value = false ∧ Orthogonal rows value := by
  constructor
  · intro h
    exact ⟨h row (by simp), fun r hr => h r (by simp [hr])⟩
  · intro ⟨hrow, hrows⟩ r hr
    rcases List.mem_cons.mp hr with h | h
    · subst r; exact hrow
    · exact hrows r h

private theorem bool_xor_false_iff (a b : Bool) : (a ^^ b) = false ↔ a = b := by
  cases a <;> cases b <;> decide

theorem same_syndrome_iff_orthogonal_xor (rows : List (Bits n)) (a b : Bits n) :
    syndrome rows a = syndrome rows b ↔ Orthogonal rows (xor a b) := by
  induction rows with
  | nil =>
    constructor
    · intro _ row hr; cases hr
    · intro _; rfl
  | cons row rows ih =>
    change (dot row a :: syndrome rows a) = (dot row b :: syndrome rows b) ↔ _
    rw [List.cons.injEq, orthogonal_cons, dot_xor_right, bool_xor_false_iff, ih]

end QECLang
