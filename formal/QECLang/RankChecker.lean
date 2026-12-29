import QECLang.RankMatrix

namespace QECLang.BinaryRank

/-- This checker uses only the three products. It never enumerates the span. -/
def check (A : Mat m n) (U : Mat m r) (V : Mat r n) (W : Mat r m) (Z : Mat n r) : Bool :=
  decide (A = mul U V) && (decide (mul W U = ident r) && decide (mul V Z = ident r))

theorem check_iff (A : Mat m n) (U : Mat m r) (V : Mat r n) (W : Mat r m) (Z : Mat n r) :
    check A U V W Z = true ↔
      A = mul U V ∧ mul W U = ident r ∧ mul V Z = ident r := by
  simp only [check, Bool.and_eq_true_iff, decide_eq_true_eq]

theorem check_sound {A : Mat m n} {U : Mat m r} {V : Mat r n} {W : Mat r m} {Z : Mat n r}
    (ok : check A U V W Z = true) : rank A = r := by
  obtain ⟨h, l, k⟩ := (check_iff A U V W Z).mp ok
  exact rank_certificate h l k

/-- Preserve the column count even if no rows were supplied. -/
structure Raw where
  width : Nat
  data : List (List Bool)

private def readRows (n : Nat) : (m : Nat) → List (List Bool) → Option (Mat m n)
  | 0, [] => some .nil
  | m+1, x :: xs =>
    match parse n x, readRows n m xs with
    | some b, some bs => some (.cons b bs)
    | _, _ => none
  | _, _ => none

def readMat (m n : Nat) (a : Raw) : Option (Mat m n) :=
  if a.width = n then readRows n m a.data else none

private theorem readRows_shape {xs : List (List Bool)} {A : Mat m n}
    (h : readRows n m xs = some A) : xs.length = m ∧ ∀ x ∈ xs, x.length = n := by
  induction m generalizing xs with
  | zero =>
    cases xs with
    | nil => exact ⟨rfl, fun _ hx => by cases hx⟩
    | cons => cases h
  | succ m ih =>
    cases xs with
    | nil => cases h
    | cons x xs =>
      rw [readRows] at h
      split at h
      · rename_i b bs hx ht
        obtain ⟨len, rest⟩ := ih ht
        refine ⟨congrArg Nat.succ len, ?_⟩
        intro y hy
        rcases List.mem_cons.mp hy with eq | tail
        · rw [eq]; exact parse_length hx
        · exact rest y tail
      · cases h

def HasShape (a : Raw) (m n : Nat) : Prop :=
  a.width = n ∧ a.data.length = m ∧ ∀ x ∈ a.data, x.length = n

theorem readMat_shape {a : Raw} {A : Mat m n} (h : readMat m n a = some A) :
    HasShape a m n := by
  unfold readMat at h
  split at h
  · exact ⟨by assumption, readRows_shape h⟩
  · cases h

def checkRaw (m n r : Nat) (a u v w z : Raw) : Bool :=
  decide (r ≤ min m n) &&
    match readMat m n a, readMat m r u, readMat r n v, readMat r m w, readMat n r z with
    | some A, some U, some V, some W, some Z => check A U V W Z
    | _, _, _, _, _ => false

theorem checkRaw_sound {m n r : Nat} {a u v w z : Raw}
    (ok : checkRaw m n r a u v w z = true) :
    r ≤ min m n ∧ ∃ (A : Mat m n) (U : Mat m r) (V : Mat r n) (W : Mat r m) (Z : Mat n r),
      readMat m n a = some A ∧ readMat m r u = some U ∧ readMat r n v = some V ∧
      readMat r m w = some W ∧ readMat n r z = some Z ∧
      A = mul U V ∧ mul W U = ident r ∧ mul V Z = ident r ∧ rank A = r := by
  unfold checkRaw at ok
  obtain ⟨dims, body⟩ := Bool.and_eq_true_iff.mp ok
  refine ⟨of_decide_eq_true dims, ?_⟩
  split at body
  · rename_i A U V W Z ha hu hv hw hz
    obtain ⟨eq, l, k⟩ := (check_iff A U V W Z).mp body
    exact ⟨A, U, V, W, Z, ha, hu, hv, hw, hz, eq, l, k, check_sound body⟩
  · contradiction

theorem checkRaw_shapes {m n r : Nat} {a u v w z : Raw}
    (ok : checkRaw m n r a u v w z = true) :
    HasShape a m n ∧ HasShape u m r ∧ HasShape v r n ∧ HasShape w r m ∧ HasShape z n r := by
  obtain ⟨_, _, _, _, _, _, ha, hu, hv, hw, hz, _⟩ := checkRaw_sound ok
  exact ⟨readMat_shape ha, readMat_shape hu, readMat_shape hv, readMat_shape hw, readMat_shape hz⟩

/-- Intrinsic rank of just the parsed source, independent of any witness. -/
def rankOf (m n : Nat) (a : Raw) : Option Nat := (readMat m n a).map rank

theorem checkRaw_rank {m n r : Nat} {a u v w z : Raw}
    (ok : checkRaw m n r a u v w z = true) : rankOf m n a = some r := by
  obtain ⟨_, _, _, _, _, _, ha, _, _, _, _, _, _, _, eq⟩ := checkRaw_sound ok
  rw [rankOf, ha, Option.map_some, eq]

end QECLang.BinaryRank
