import QECLang.Weight

namespace QECLang

/-- Every physical site occupied by the first vector is occupied by the second. -/
def SupportSubset : Bits n → Bits n → Prop
  | .nil, .nil => True
  | .cons a as, .cons b bs => (a = true → b = true) ∧ SupportSubset as bs

theorem supportSubset_refl (value : Bits n) : SupportSubset value value := by
  induction value with
  | nil => trivial
  | cons bit tail ih => exact ⟨fun h => h, ih⟩

/-- For contained support, XOR removes precisely the occupied sites of the subset. -/
theorem weight_xor_of_supportSubset {subset value : Bits n}
    (h : SupportSubset subset value) : weight (xor value subset) + weight subset = weight value := by
  induction subset with
  | nil => cases value; rfl
  | cons bit tail ih =>
    cases value with
    | cons other rest =>
      obtain ⟨head, contained⟩ := h
      have tailWeight := ih contained
      cases bit <;> cases other
      · simpa [weight, xor] using tailWeight
      · simpa [weight, xor, Nat.add_assoc] using tailWeight
      · cases head rfl
      · simpa [weight, xor, Nat.add_left_comm] using tailWeight

theorem supportSubset_weight_le {subset value : Bits n} (h : SupportSubset subset value) :
    weight subset ≤ weight value := by
  rw [← weight_xor_of_supportSubset h]
  exact Nat.le_add_left _ _

theorem supportSubset_weight_lt {subset value : Bits n}
    (h : SupportSubset subset value) (proper : subset ≠ value) : weight subset < weight value := by
  have difference_nonzero : xor value subset ≠ zero n := by
    intro equal
    have cancelled := congrArg (fun word => xor word subset) equal
    change xor (xor value subset) subset = xor (zero n) subset at cancelled
    rw [xor_cancel_right, xor_zero_left] at cancelled
    exact proper cancelled.symm
  have positive : 0 < weight (xor value subset) := by
    have nonzero : weight (xor value subset) ≠ 0 := by
      intro equal
      exact difference_nonzero ((weight_eq_zero_iff _).mp equal)
    exact Nat.pos_of_ne_zero nonzero
  rw [← weight_xor_of_supportSubset h]
  exact Nat.lt_add_of_pos_left positive

theorem contained_removal_weight_lt {subset value : Bits n}
    (h : SupportSubset subset value) (nonempty : subset ≠ zero n) :
    weight (xor value subset) < weight value := by
  have positive : 0 < weight subset := by
    have nonzero : weight subset ≠ 0 := by
      intro equal
      exact nonempty ((weight_eq_zero_iff _).mp equal)
    exact Nat.pos_of_ne_zero nonzero
  rw [← weight_xor_of_supportSubset h]
  exact Nat.lt_add_of_pos_right positive

/-- A sector cycle with a nontrivial class in the original full stabilizer span. -/
def NontrivialCycle (same opposite : List (Bits n)) (value : Bits n) : Prop :=
  Orthogonal opposite value ∧ ¬ InSpan same value

/-- Minimum physical Hamming weight among nontrivial cycles of this sector. -/
def MinimumNontrivial (same opposite : List (Bits n)) (value : Bits n) : Prop :=
  NontrivialCycle same opposite value ∧
    ∀ candidate, NontrivialCycle same opposite candidate → weight value ≤ weight candidate

/-- Every original same-sector check commutes with every opposite-sector check. -/
def ChecksCommute (same opposite : List (Bits n)) : Prop :=
  ∀ row, row ∈ same → Orthogonal opposite row

theorem span_orthogonal_of_checksCommute {same opposite : List (Bits n)} {value : Bits n}
    (commute : ChecksCommute same opposite) (member : InSpan same value) :
    Orthogonal opposite value := by
  induction member with
  | zero =>
    intro row _
    rw [dot_comm, dot_zero]
  | add rowMember _ ih => exact orthogonal_xor (commute _ rowMember) ih

/-- Removing a contained nonempty stabilizer cycle preserves its nontrivial class. -/
theorem remove_contained_stabilizer_cycle {same opposite : List (Bits n)}
    {value stabilizer : Bits n} (logical : NontrivialCycle same opposite value)
    (member : InSpan same stabilizer) (cycle : Orthogonal opposite stabilizer)
    (contained : SupportSubset stabilizer value) (nonempty : stabilizer ≠ zero n) :
    NontrivialCycle same opposite (xor value stabilizer) ∧
      weight (xor value stabilizer) < weight value := by
  refine ⟨⟨orthogonal_xor logical.1 cycle, ?_⟩, contained_removal_weight_lt contained nonempty⟩
  intro removedMember
  have restored := span_xor removedMember member
  rw [xor_cancel_right] at restored
  exact logical.2 restored

/-- The CSS commutation premise supplies the cycle condition for any stabilizer. -/
theorem remove_contained_stabilizer {same opposite : List (Bits n)}
    {value stabilizer : Bits n} (commute : ChecksCommute same opposite)
    (logical : NontrivialCycle same opposite value) (member : InSpan same stabilizer)
    (contained : SupportSubset stabilizer value) (nonempty : stabilizer ≠ zero n) :
    NontrivialCycle same opposite (xor value stabilizer) ∧
      weight (xor value stabilizer) < weight value := by
  exact remove_contained_stabilizer_cycle logical member
    (span_orthogonal_of_checksCommute commute member) contained nonempty

/-- A minimum nontrivial logical contains no nonempty stabilizer support. -/
theorem minimum_no_nonempty_stabilizer_subset {same opposite : List (Bits n)}
    {value stabilizer : Bits n} (commute : ChecksCommute same opposite)
    (minimum : MinimumNontrivial same opposite value)
    (contained : SupportSubset stabilizer value) (nonempty : stabilizer ≠ zero n) :
    ¬ InSpan same stabilizer := by
  intro member
  have removal := remove_contained_stabilizer commute minimum.1 member contained nonempty
  have lower := minimum.2 _ removal.1
  exact Nat.not_lt_of_ge lower removal.2

/-- A proper nonempty zero-syndrome subset contradicts minimum logical weight.
If it is nontrivial, it is already a smaller logical. If it is a stabilizer,
its removal gives a smaller logical. This is the branch-pruning argument. -/
theorem minimum_no_proper_cycle_subset {same opposite : List (Bits n)}
    {value subset : Bits n} (minimum : MinimumNontrivial same opposite value)
    (contained : SupportSubset subset value) (nonempty : subset ≠ zero n)
    (proper : subset ≠ value) : ¬ Orthogonal opposite subset := by
  intro cycle
  have notMember : ¬ InSpan same subset := by
    intro member
    have removal := remove_contained_stabilizer_cycle minimum.1 member cycle contained nonempty
    have lower := minimum.2 _ removal.1
    exact Nat.not_lt_of_ge lower removal.2
  have lower := minimum.2 subset ⟨cycle, notMember⟩
  exact Nat.not_lt_of_ge lower (supportSubset_weight_lt contained proper)

/-- Empty support and the whole logical are the only contained cycles of a minimum logical. -/
theorem minimum_cycle_subset_zero_or_self {same opposite : List (Bits n)}
    {value subset : Bits n} (minimum : MinimumNontrivial same opposite value)
    (contained : SupportSubset subset value) (cycle : Orthogonal opposite subset) :
    subset = zero n ∨ subset = value := by
  by_cases empty : subset = zero n
  · exact Or.inl empty
  by_cases whole : subset = value
  · exact Or.inr whole
  exact False.elim (minimum_no_proper_cycle_subset minimum contained empty whole cycle)

namespace MinimalSupportFixtures

def value : Bits 2 := .cons true (.cons true .nil)
def subset : Bits 2 := .cons true (.cons false .nil)
def dual : Bits 2 := .cons false (.cons true .nil)

theorem contained : SupportSubset subset value := by simp [subset, value, SupportSubset]
theorem nonempty : subset ≠ zero 2 := by decide

theorem removal_is_lighter : weight (xor value subset) < weight value :=
  contained_removal_weight_lt contained nonempty

theorem removal_weight : weight (xor value subset) = 1 := by decide

theorem subset_member : InSpan [subset] subset := by
  have added : InSpan [subset] (xor subset (zero 2)) := .add (by simp) .zero
  simpa using added

theorem value_logical : NontrivialCycle [subset] [] value := by
  refine ⟨?_, odd_pairing_not_in_span (dual := dual) ?_ (by decide)⟩
  · intro row absent; cases absent
  · intro row member
    have equal : row = subset := by simpa using member
    subst row
    decide

theorem checks_commute : ChecksCommute [subset] [] := by
  intro _ _ _ absent
  cases absent

theorem removal_logical : NontrivialCycle [subset] [] (xor value subset) ∧
    weight (xor value subset) < weight value :=
  remove_contained_stabilizer checks_commute value_logical subset_member contained nonempty

theorem value_not_minimum : ¬ MinimumNontrivial [subset] [] value := by
  intro minimum
  exact Nat.not_lt_of_ge (minimum.2 _ removal_logical.1) removal_logical.2

end MinimalSupportFixtures
end QECLang
