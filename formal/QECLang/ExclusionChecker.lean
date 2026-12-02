import QECLang.Weight
import QECLang.Checker

namespace QECLang

/-- Enumerate every typed physical binary vector; intended for explicitly small widths. -/
def allBits : (n : Nat) → List (Bits n)
  | 0 => [.nil]
  | n + 1 => (allBits n).map (Bits.cons false) ++ (allBits n).map (Bits.cons true)

private theorem mappedMember (f : α → β) {x : α} {xs : List α} (h : x ∈ xs) :
    f x ∈ xs.map f := by
  induction h with
  | head => exact List.mem_cons_self
  | tail y _ ih => exact List.mem_cons_of_mem (f y) ih

private theorem anyWitness {xs : List α} {f : α → Bool} (h : xs.any f = true) :
    ∃ x ∈ xs, f x = true := by
  induction xs with
  | nil => cases h
  | cons x xs ih =>
    rw [List.any_cons] at h
    cases hx : f x with
    | true => exact ⟨x, List.mem_cons_self, hx⟩
    | false =>
      rw [hx] at h
      obtain ⟨y, hy, fy⟩ := ih h
      exact ⟨y, List.mem_cons_of_mem x hy, fy⟩

private theorem allMembers {xs : List α} {f : α → Bool} (h : xs.all f = true) :
    ∀ x ∈ xs, f x = true := by
  induction xs with
  | nil => intro x hx; cases hx
  | cons y ys ih =>
    rw [List.all_cons] at h
    obtain ⟨hy, ht⟩ := Bool.and_eq_true_iff.mp h
    intro x hx
    rcases List.mem_cons.mp hx with eq | tail
    · exact eq ▸ hy
    · exact ih ht x tail

theorem allBits_complete (value : Bits n) : value ∈ allBits n := by
  induction value with
  | nil => exact List.mem_cons_self
  | cons bit tail ih =>
    cases bit with
    | false => exact List.mem_append_left _ (mappedMember (Bits.cons false) ih)
    | true => exact List.mem_append_right _ (mappedMember (Bits.cons true) ih)

/-- Evaluate strictly increasing generator indices, rejecting missing rows. -/
private def evalGeneratorsFrom (rows : List (Bits n)) (minimum : Nat) :
    List Nat → Option (Bits n)
  | [] => some (zero n)
  | index :: rest =>
      if minimum ≤ index then
        match rows[index]?, evalGeneratorsFrom rows (index + 1) rest with
        | some row, some tail => some (xor row tail)
        | _, _ => none
      else none

def evalGenerators (rows : List (Bits n)) (indices : List Nat) : Option (Bits n) :=
  evalGeneratorsFrom rows 0 indices

private theorem evalGeneratorsFrom_sound {rows : List (Bits n)} {indices : List Nat}
    {minimum : Nat} {value : Bits n} (h : evalGeneratorsFrom rows minimum indices = some value) :
    InSpan rows value := by
  induction indices generalizing minimum value with
  | nil =>
    change some (zero n) = some value at h
    cases h
    exact InSpan.zero
  | cons index rest ih =>
    by_cases ordered : minimum ≤ index
    · cases hr : rows[index]? with
      | none => simp [evalGeneratorsFrom, ordered, hr] at h
      | some row =>
        cases ht : evalGeneratorsFrom rows (index + 1) rest with
        | none => simp [evalGeneratorsFrom, ordered, hr, ht] at h
        | some tail =>
          have equal : xor row tail = value := by
            simpa [evalGeneratorsFrom, ordered, hr, ht] using h
          rw [← equal]
          exact InSpan.add (List.mem_of_getElem? hr) (ih ht)
    · simp [evalGeneratorsFrom, ordered] at h

theorem evalGenerators_sound {rows : List (Bits n)} {indices : List Nat} {value : Bits n}
    (h : evalGenerators rows indices = some value) : InSpan rows value :=
  evalGeneratorsFrom_sound h

/-- Translate coefficient rows without interpreting any producer ordering or syndrome table. -/
def evalMemberships (rows : List (Bits n)) : List (List Nat) → Option (List (Bits n))
  | [] => some []
  | indices :: rest =>
      match evalGenerators rows indices, evalMemberships rows rest with
      | some value, some values => some (value :: values)
      | _, _ => none

theorem evalMemberships_sound {rows : List (Bits n)} {memberships : List (List Nat)}
    {values : List (Bits n)} (h : evalMemberships rows memberships = some values) :
    ∀ value ∈ values, InSpan rows value := by
  induction memberships generalizing values with
  | nil =>
    change some [] = some values at h
    cases h
    intro value absent
    cases absent
  | cons indices rest ih =>
    cases hv : evalGenerators rows indices with
    | none => simp [evalMemberships, hv] at h
    | some value =>
      cases ht : evalMemberships rows rest with
      | none => simp [evalMemberships, hv, ht] at h
      | some tail =>
        have equal : value :: tail = values := by simpa [evalMemberships, hv, ht] using h
        rw [← equal]
        intro candidate member
        rcases List.mem_cons.mp member with same | later
        · rw [same]
          exact evalGenerators_sound hv
        · exact ih ht candidate later

/-- First test direct membership, then stream pairs without storing their XOR table. -/
def coveredByPairs (pool : List (Bits n)) (value : Bits n) : Bool :=
  if pool.any (fun member => decide (value = member)) then true
  else pool.any (fun left => pool.any (fun right => decide (value = xor left right)))

theorem coveredByPairs_sound {rows pool : List (Bits n)} {value : Bits n}
    (valid : ∀ member ∈ pool, InSpan rows member) (h : coveredByPairs pool value = true) :
    InSpan rows value := by
  cases direct : pool.any (fun member => decide (value = member)) with
  | true =>
    obtain ⟨member, belongs, equal⟩ := anyWitness direct
    have equality : value = member := of_decide_eq_true equal
    rw [equality]
    exact valid member belongs
  | false =>
    have paired : pool.any (fun left => pool.any (fun right => decide (value = xor left right))) = true := by
      unfold coveredByPairs at h
      rw [direct] at h
      exact h
    obtain ⟨left, leftMember, rightExists⟩ := anyWitness paired
    obtain ⟨right, rightMember, equal⟩ := anyWitness rightExists
    have equality : value = xor left right := of_decide_eq_true equal
    rw [equality]
    exact span_xor (valid left leftMember) (valid right rightMember)

theorem checkRows_complete {rows : List (Bits n)} {value : Bits n}
    (orthogonal : Orthogonal rows value) : checkRows rows value = true := by
  induction rows with
  | nil => rfl
  | cons row rest ih =>
    have first := orthogonal row List.mem_cons_self
    have tail : Orthogonal rest value := by
      intro other member
      exact orthogonal other (List.mem_cons_of_mem row member)
    simp [checkRows, first, ih tail]

private def checkExcludedWord (opposite : List (Bits n)) (through : Nat)
    (pool : List (Bits n)) (value : Bits n) : Bool :=
  if weight value ≤ through then
    if checkRows opposite value then coveredByPairs pool value else true
  else true

/-- Independent finite exclusion checker for translated coefficient literals.

Zero is included in the stabilizer pool. A low-weight zero-syndrome word must
be a listed stabilizer or the XOR of two listed stabilizers. This sufficient
criterion is checked directly over all physical words; no Python branching,
representative choice, native membership-row order, or work report is trusted.
Enumeration is exponential in n; external callers must bound literal width and
coefficient-list sizes before asking the Lean kernel to reduce a concrete check.
-/
def checkExclusion (same opposite : List (Bits n)) (through : Nat)
    (memberships : List (List Nat)) : Bool :=
  match evalMemberships same memberships with
  | none => false
  | some values => (allBits n).all (checkExcludedWord opposite through (zero n :: values))

theorem checkExclusion_sound {same opposite : List (Bits n)} {through : Nat}
    {memberships : List (List Nat)} (h : checkExclusion same opposite through memberships = true) :
    ∀ value, weight value ≤ through → Orthogonal opposite value → InSpan same value := by
  cases parsed : evalMemberships same memberships with
  | none =>
    unfold checkExclusion at h
    rw [parsed] at h
    cases h
  | some values =>
    have all : (allBits n).all (checkExcludedWord opposite through (zero n :: values)) = true := by
      unfold checkExclusion at h
      rw [parsed] at h
      exact h
    have valid : ∀ member ∈ zero n :: values, InSpan same member := by
      intro member belongs
      rcases List.mem_cons.mp belongs with empty | present
      · rw [empty]
        exact InSpan.zero
      · exact evalMemberships_sound parsed member present
    intro value small orthogonal
    have checked := allMembers all value (allBits_complete value)
    have covered : coveredByPairs (zero n :: values) value = true := by
      unfold checkExcludedWord at checked
      rw [if_pos small, checkRows_complete orthogonal] at checked
      exact checked
    exact coveredByPairs_sound valid covered

end QECLang
