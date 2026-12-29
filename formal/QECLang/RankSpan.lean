import QECLang.ExclusionChecker

namespace QECLang.BinaryRank

/- Elementary finite counting. Keep the same dependency policy as the parity proofs. -/
theorem imageMem (f : α → β) {x : α} {xs : List α} (h : x ∈ xs) :
    f x ∈ xs.map f := by
  induction h with
  | head => exact List.mem_cons_self
  | tail y _ ih => exact List.mem_cons_of_mem (f y) ih

private theorem imageFrom (f : α → β) {y : β} {xs : List α} (h : y ∈ xs.map f) :
    ∃ x ∈ xs, f x = y := by
  induction xs with
  | nil => cases h
  | cons a xs ih =>
    cases h with
    | head => exact ⟨a, List.mem_cons_self, rfl⟩
    | tail _ ht =>
      obtain ⟨x, hx, eq⟩ := ih ht
      exact ⟨x, List.mem_cons_of_mem a hx, eq⟩

private theorem uniqueMap (f : α → β) (inj : ∀ a b, f a = f b → a = b)
    {xs : List α} (unique : xs.Nodup) : (xs.map f).Nodup := by
  induction xs with
  | nil => exact List.nodup_nil
  | cons x xs ih =>
    obtain ⟨absent, tail⟩ := List.nodup_cons.mp unique
    refine List.nodup_cons.mpr ⟨?_, ih tail⟩
    intro h
    obtain ⟨a, ha, eq⟩ := imageFrom f h
    exact absent (inj a x eq ▸ ha)

private theorem uniqueAppend {xs ys : List α} (left : xs.Nodup) (right : ys.Nodup)
    (disjoint : ∀ x ∈ xs, x ∉ ys) : (xs ++ ys).Nodup := by
  induction xs with
  | nil => exact right
  | cons a xs ih =>
    obtain ⟨absent, tail⟩ := List.nodup_cons.mp left
    refine List.nodup_cons.mpr ⟨?_, ih tail (fun x hx => disjoint x (List.mem_cons_of_mem a hx))⟩
    intro h
    exact (List.mem_append.mp h).elim absent (disjoint a List.mem_cons_self)

private theorem removeOne {x : α} {xs : List α} (h : x ∈ xs) :
    ∃ ys : List α, ys.length + 1 = xs.length ∧ ∀ y ∈ xs, y ≠ x → y ∈ ys := by
  induction h with
  | head tail =>
    refine ⟨tail, rfl, ?_⟩
    intro y hy ne
    exact (List.mem_cons.mp hy).resolve_left ne
  | tail a _ ih =>
    obtain ⟨ys, len, rest⟩ := ih
    refine ⟨a :: ys, congrArg Nat.succ len, ?_⟩
    intro y hy ne
    cases hy with
    | head => exact List.mem_cons_self
    | tail _ ht => exact List.mem_cons_of_mem a (rest y ht ne)

/-- A list covering a duplicate-free population has at least as many entries. -/
theorem length_le_cover {xs ys : List α} (unique : xs.Nodup)
    (cover : ∀ x ∈ xs, x ∈ ys) : xs.length ≤ ys.length := by
  induction xs generalizing ys with
  | nil => exact Nat.zero_le _
  | cons x xs ih =>
    obtain ⟨absent, tail⟩ := List.nodup_cons.mp unique
    obtain ⟨zs, len, rest⟩ := removeOne (cover x List.mem_cons_self)
    rw [← len]
    refine Nat.succ_le_succ (ih tail ?_)
    intro y hy
    exact rest y (cover y (List.mem_cons_of_mem x hy)) (fun eq => absent (eq ▸ hy))

theorem allBits_size (n : Nat) : (allBits n).length = 2^n := by
  induction n with
  | zero => rfl
  | succ n ih =>
    rw [allBits, List.length_append, List.length_map, List.length_map, ih, Nat.pow_succ, Nat.mul_two]

theorem allBits_unique (n : Nat) : (allBits n).Nodup := by
  induction n with
  | zero => simp [allBits]
  | succ n ih =>
    have distinct (b : Bool) := uniqueMap (Bits.cons b) (fun _ _ eq => (Bits.cons.inj eq).2) ih
    apply uniqueAppend (distinct false) (distinct true)
    intro x hx hx'
    obtain ⟨_, _, eq⟩ := imageFrom _ hx
    obtain ⟨_, _, eq'⟩ := imageFrom _ hx'
    cases (Bits.cons.inj (eq.trans eq'.symm)).1

theorem pow2_reflect {a b : Nat} (h : 2^a ≤ 2^b) : a ≤ b :=
  Nat.le_of_not_lt (fun gt => Nat.not_lt_of_ge h (Nat.pow_lt_pow_of_lt (by decide) gt))

/-- The previously generated space and, for an independent row, its translate. -/
def elements : List (Bits n) → List (Bits n)
  | [] => [zero n]
  | x :: xs =>
    let s := elements xs
    if x ∈ s then s else s ++ s.map (xor x)

/-- Count independent row extensions, processing rows from the end. -/
def rowRank : List (Bits n) → Nat
  | [] => 0
  | x :: xs => if x ∈ elements xs then rowRank xs else rowRank xs + 1

private theorem splitSpan (x : Bits n) (xs : List (Bits n)) {v : Bits n}
    (h : InSpan (x :: xs) v) : InSpan xs v ∨ InSpan xs (xor x v) := by
  induction h with
  | zero => exact Or.inl .zero
  | @add y v hy _ ih =>
    rcases List.mem_cons.mp hy with eq | tail
    · subst y
      rw [xor_cancel_left]
      exact ih.symm
    · rcases ih with hv | hv
      · exact Or.inl (.add tail hv)
      · rw [← xor_assoc, xor_comm x y, xor_assoc]
        exact Or.inr (.add tail hv)

theorem extendSpan (x : Bits n) {xs : List (Bits n)} {v : Bits n}
    (h : InSpan xs v) : InSpan (x :: xs) v := by
  induction h with
  | zero => exact .zero
  | add hy _ ih => exact .add (List.mem_cons_of_mem x hy) ih

theorem mem_elements (xs : List (Bits n)) (v : Bits n) :
    v ∈ elements xs ↔ InSpan xs v := by
  induction xs generalizing v with
  | nil =>
    rw [elements, List.mem_singleton]
    constructor
    · intro eq; rw [eq]; exact .zero
    · intro h
      cases h with
      | zero => rfl
      | add hy _ => cases hy
  | cons x xs ih =>
    simp only [elements]
    split <;> rename_i present
    · constructor
      · exact fun h => extendSpan x ((ih v).mp h)
      · intro h
        apply (ih v).mpr
        rcases splitSpan x xs h with hv | hv
        · exact hv
        · exact span_xor_cancel_left ((ih x).mp present) hv
    · rw [List.mem_append]
      constructor
      · rintro (hv | hv)
        · exact extendSpan x ((ih v).mp hv)
        · obtain ⟨y, hy, eq⟩ := imageFrom _ hv
          rw [← eq]
          exact .add List.mem_cons_self (extendSpan x ((ih y).mp hy))
      · intro h
        rcases splitSpan x xs h with hv | hv
        · exact Or.inl ((ih v).mpr hv)
        · have mem := imageMem (xor x) ((ih _).mpr hv)
          rw [xor_cancel_left] at mem
          exact Or.inr mem

theorem elements_unique (xs : List (Bits n)) : (elements xs).Nodup := by
  induction xs with
  | nil => simp [elements]
  | cons x xs ih =>
    simp only [elements]
    split <;> rename_i present
    · exact ih
    · have inj : ∀ a b : Bits n, xor x a = xor x b → a = b := by
        intro a b eq
        simpa using congrArg (xor x) eq
      apply uniqueAppend ih (uniqueMap _ inj ih)
      intro a ha hb
      obtain ⟨b, h, eq⟩ := imageFrom _ hb
      apply present
      apply (mem_elements xs x).mpr
      rw [← eq] at ha
      exact span_xor_cancel_right ((mem_elements xs b).mp h) ((mem_elements xs _).mp ha)

theorem elements_size (xs : List (Bits n)) : (elements xs).length = 2^(rowRank xs) := by
  induction xs with
  | nil => rfl
  | cons x xs ih =>
    simp only [elements, rowRank]
    split
    · exact ih
    · rw [List.length_append, List.length_map, ih, Nat.pow_succ, Nat.mul_two]

end QECLang.BinaryRank
