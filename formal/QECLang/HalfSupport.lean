import QECLang.Weight

namespace QECLang

/-- A syndrome attained by a physical vector within the small radius. -/
def SmallSyndrome (opposite : List (Bits n)) (radius : Nat) (value : List Bool) : Prop :=
  ∃ q : Bits n, weight q ≤ radius ∧ syndrome opposite q = value

/-- Representatives are required only for syndromes attained at the small radius.
The function is keyed by the complete syndrome, so equal syndromes share a vector.
No minimality or canonical-order property is needed for the mathematical criterion. -/
def RadiusRepresentatives (opposite : List (Bits n)) (radius : Nat)
    (representatives : List Bool → Bits n) : Prop :=
  ∀ value, SmallSyndrome opposite radius value →
    weight (representatives value) ≤ radius ∧ syndrome opposite (representatives value) = value

/-- Every cycle in the stated Hamming ball lies in the same-sector generator span.
This predicate does not assert the existence of any nontrivial logical operator. -/
def ExclusionThrough (same opposite : List (Bits n)) (through : Nat) : Prop :=
  ∀ e : Bits n, weight e ≤ through → Orthogonal opposite e → InSpan same e

/-- All large-ball stars are stabilizers, including the stars of small vectors.
In particular this does not restrict the obligations to an exact-weight shell. -/
def HalfSupportStars (same opposite : List (Bits n)) (small large : Nat)
    (representatives : List Bool → Bits n) : Prop :=
  ∀ p : Bits n, weight p ≤ large → SmallSyndrome opposite small (syndrome opposite p) →
    InSpan same (xor p (representatives (syndrome opposite p)))

theorem half_support_necessary {same opposite : List (Bits n)} {a b : Nat}
    {representatives : List Bool → Bits n}
    (valid : RadiusRepresentatives opposite a representatives)
    (excluded : ExclusionThrough same opposite (a+b)) :
    HalfSupportStars same opposite a b representatives := by
  intro p hp attained
  obtain ⟨bound, sameSyndrome⟩ := valid (syndrome opposite p) attained
  have cycle : Orthogonal opposite (xor p (representatives (syndrome opposite p))) :=
    (same_syndrome_iff_orthogonal_xor _ _ _).mp sameSyndrome.symm
  have smallWeight : weight (xor p (representatives (syndrome opposite p))) ≤ a+b := by
    calc
      _ ≤ weight p + weight (representatives (syndrome opposite p)) := weight_xor_le _ _
      _ ≤ b+a := Nat.add_le_add hp bound
      _ = a+b := Nat.add_comm b a
  exact excluded _ smallWeight cycle

/-- Soundness uses the actual finite-vector split, not an assumed splitting oracle.
For this direction a common syndrome-keyed representative and both stars suffice. -/
theorem half_support_sufficient {same opposite : List (Bits n)} {a b : Nat}
    {representatives : List Bool → Bits n} (small_le_large : a ≤ b)
    (stars : HalfSupportStars same opposite a b representatives) :
    ExclusionThrough same opposite (a+b) := by
  intro e bound cycle
  obtain ⟨p, q, split, hp, hq⟩ := weight_split e a b bound
  have splitCycle : Orthogonal opposite (xor p q) := by rw [split]; exact cycle
  have equalSyndrome : syndrome opposite p = syndrome opposite q :=
    (same_syndrome_iff_orthogonal_xor _ _ _).mpr splitCycle
  have pSmall : SmallSyndrome opposite a (syndrome opposite p) :=
    ⟨q, hq, equalSyndrome.symm⟩
  have qSmall : SmallSyndrome opposite a (syndrome opposite q) := ⟨q, hq, rfl⟩
  have pStar := stars p hp pSmall
  have qStar := stars q (Nat.le_trans hq small_le_large) qSmall
  rw [← equalSyndrome] at qStar
  have combined := span_xor pStar qStar
  rw [xor_pair_cancel, split] at combined
  exact combined

/-- Exact half-support criterion over supplied typed rows. Checking a serialized
membership stock and establishing its complete coverage are separate obligations. -/
theorem half_support_criterion {same opposite : List (Bits n)} {a b : Nat}
    {representatives : List Bool → Bits n} (small_le_large : a ≤ b)
    (valid : RadiusRepresentatives opposite a representatives) :
    ExclusionThrough same opposite (a+b) ↔ HalfSupportStars same opposite a b representatives := by
  exact ⟨half_support_necessary valid, half_support_sufficient small_le_large⟩

theorem half_support_even {same opposite : List (Bits n)} (radius : Nat)
    {representatives : List Bool → Bits n}
    (valid : RadiusRepresentatives opposite radius representatives) :
    ExclusionThrough same opposite (2*radius) ↔
      HalfSupportStars same opposite radius radius representatives := by
  simpa [Nat.two_mul] using half_support_criterion (Nat.le_refl radius) valid

theorem half_support_odd {same opposite : List (Bits n)} (radius : Nat)
    {representatives : List Bool → Bits n}
    (valid : RadiusRepresentatives opposite radius representatives) :
    ExclusionThrough same opposite (2*radius+1) ↔
      HalfSupportStars same opposite radius (radius+1) representatives := by
  simpa [Nat.two_mul, Nat.add_assoc] using half_support_criterion (Nat.le_succ radius) valid

/-- The small radius is floor(t/2); t-floor(t/2) is the large radius. -/
theorem half_support_threshold {same opposite : List (Bits n)} (through : Nat)
    {representatives : List Bool → Bits n}
    (valid : RadiusRepresentatives opposite (through/2) representatives) :
    ExclusionThrough same opposite through ↔
      HalfSupportStars same opposite (through/2) (through-through/2) representatives := by
  have doubled : through/2 + through/2 ≤ through := by
    simpa [Nat.mul_two] using Nat.div_mul_le_self through 2
  have ordered : through/2 ≤ through-through/2 := Nat.le_sub_of_add_le doubled
  have total : through/2 + (through-through/2) = through :=
    Nat.add_sub_of_le (Nat.div_le_self through 2)
  have criterion := half_support_criterion (same := same) ordered valid
  rw [total] at criterion
  exact criterion

/-- Physical width bounds weight, so traversal may clip an arbitrary threshold. -/
theorem exclusion_clip (same opposite : List (Bits n)) (through : Nat) :
    ExclusionThrough same opposite (min through n) ↔ ExclusionThrough same opposite through := by
  constructor
  · intro excluded e bound cycle
    exact excluded e (Nat.le_min.mpr ⟨bound, weight_le_width e⟩) cycle
  · intro excluded e bound cycle
    exact excluded e (Nat.le_trans bound (Nat.min_le_left through n)) cycle

theorem half_support_clipped {same opposite : List (Bits n)} (through : Nat)
    {representatives : List Bool → Bits n}
    (valid : RadiusRepresentatives opposite ((min through n)/2) representatives) :
    ExclusionThrough same opposite through ↔
      HalfSupportStars same opposite ((min through n)/2)
        (min through n - (min through n)/2) representatives := by
  exact (exclusion_clip same opposite through).symm.trans
    (half_support_threshold (min through n) valid)

/-- Exclusion gives a lower bound for each nontrivial cycle, conditionally on one. -/
theorem exclusion_weight_lower {same opposite : List (Bits n)} {through : Nat}
    (excluded : ExclusionThrough same opposite through) {value : Bits n}
    (cycle : Orthogonal opposite value) (nontrivial : ¬ InSpan same value) :
    through+1 ≤ weight value := by
  have cannotBeSmall : ¬ weight value ≤ through := fun bound => nontrivial (excluded _ bound cycle)
  exact Nat.lt_of_not_ge cannotBeSmall

/-- A finite interval explicitly includes a nontrivial upper witness as well as
the universal lower statement. It is not inferred from exclusion alone. -/
def LogicalWeightInterval (same opposite : List (Bits n)) (lower upper : Nat) : Prop :=
  (∀ value, Orthogonal opposite value → ¬ InSpan same value → lower ≤ weight value) ∧
    ∃ value, Orthogonal opposite value ∧ ¬ InSpan same value ∧ weight value ≤ upper

theorem exclusion_with_upper_witness {same opposite : List (Bits n)} {through upper : Nat}
    (excluded : ExclusionThrough same opposite through) {value : Bits n}
    (cycle : Orthogonal opposite value) (nontrivial : ¬ InSpan same value)
    (bound : weight value ≤ upper) : LogicalWeightInterval same opposite (through+1) upper := by
  exact ⟨fun _ hc hn => exclusion_weight_lower excluded hc hn, ⟨value, cycle, nontrivial, bound⟩⟩

theorem logical_weight_interval_ordered {same opposite : List (Bits n)} {lower upper : Nat}
    (interval : LogicalWeightInterval same opposite lower upper) : lower ≤ upper := by
  obtain ⟨value, cycle, nontrivial, bound⟩ := interval.2
  exact Nat.le_trans (interval.1 value cycle nontrivial) bound

/-- A point interval has a concrete minimum-weight nontrivial cycle. -/
theorem logical_weight_interval_exact {same opposite : List (Bits n)} {distance : Nat}
    (interval : LogicalWeightInterval same opposite distance distance) :
    ∃ value, Orthogonal opposite value ∧ ¬ InSpan same value ∧ weight value = distance ∧
      ∀ candidate, Orthogonal opposite candidate → ¬ InSpan same candidate →
        weight value ≤ weight candidate := by
  obtain ⟨value, cycle, nontrivial, bound⟩ := interval.2
  have equal : weight value = distance := Nat.le_antisymm bound (interval.1 value cycle nontrivial)
  refine ⟨value, cycle, nontrivial, equal, ?_⟩
  intro candidate hc hn
  rw [equal]
  exact interval.1 candidate hc hn

/-- Full-width exclusion means every cycle is a stabilizer, not a finite distance. -/
theorem exclusion_full_width_iff (same opposite : List (Bits n)) :
    ExclusionThrough same opposite n ↔ ∀ value, Orthogonal opposite value → InSpan same value := by
  constructor
  · intro excluded value cycle
    exact excluded value (weight_le_width value) cycle
  · intro allCycles value _ cycle
    exact allCycles value cycle

theorem full_exclusion_no_logical {same opposite : List (Bits n)}
    (excluded : ExclusionThrough same opposite n) :
    ¬ ∃ value, Orthogonal opposite value ∧ ¬ InSpan same value := by
  intro ⟨value, cycle, nontrivial⟩
  exact nontrivial (excluded value (weight_le_width value) cycle)

end QECLang
