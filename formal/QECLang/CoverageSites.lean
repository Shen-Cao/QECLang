import QECLang.MinimalSupport

namespace QECLang

theorem supportSubset_trans {a b c : Bits n} (h : SupportSubset a b) (g : SupportSubset b c) :
    SupportSubset a c := by
  induction a with
  | nil => cases b; cases c; trivial
  | cons bit tail ih =>
    cases b with
    | cons _ bs =>
      cases c with
      | cons _ cs =>
        obtain ⟨ab, left⟩ := h
        obtain ⟨bc, right⟩ := g
        exact ⟨fun occupied => bc (ab occupied), ih left right⟩

theorem zero_supportSubset (value : Bits n) : SupportSubset (zero n) value := by
  induction value with
  | nil => trivial
  | cons bit tail ih => exact ⟨(fun h => by cases h), ih⟩

/-- Removing a contained support cannot occupy a new site. -/
theorem xor_subset_of_subset {site value : Bits n} (h : SupportSubset site value) :
    SupportSubset (xor value site) value := by
  induction site with
  | nil => cases value; trivial
  | cons bit tail ih =>
    cases value with
    | cons other rest =>
      obtain ⟨head, contained⟩ := h
      refine ⟨?_, ih contained⟩
      cases bit <;> cases other <;> simp at head ⊢

/-- The allowed singleton vectors in physical coordinate order. -/
def eligibleSites : Bits n → List (Bits n)
  | .nil => []
  | .cons false tail => (eligibleSites tail).map (Bits.cons false)
  | .cons true tail => Bits.cons true (zero _) :: (eligibleSites tail).map (Bits.cons false)

private theorem mem_prefixed {head : Bool} {tail : Bits n} (sites : List (Bits n)) :
    Bits.cons head tail ∈ sites.map (Bits.cons false) ↔ head = false ∧ tail ∈ sites := by
  induction sites with
  | nil => simp
  | cons site rest ih =>
    change Bits.cons head tail ∈ Bits.cons false site :: rest.map (Bits.cons false) ↔ _
    rw [List.mem_cons, ih, List.mem_cons, Bits.cons.injEq]
    cases head <;> simp

private theorem head_is_unit (tail : Bits n) :
    weight (Bits.cons true tail) = 1 ↔ tail = zero n := by
  change 1 + weight tail = 1 + 0 ↔ _
  constructor
  · intro h
    exact (weight_eq_zero_iff tail).mp (Nat.add_left_cancel h)
  · intro h
    rw [h, weight_zero]

theorem eligibleSites_iff {site allowed : Bits n} :
    site ∈ eligibleSites allowed ↔ weight site = 1 ∧ SupportSubset site allowed := by
  induction allowed with
  | nil => cases site; simp [eligibleSites, weight]
  | cons bit tail ih =>
    cases site with
    | cons head rest =>
      cases bit <;> cases head <;>
        simp only [eligibleSites, List.mem_cons, mem_prefixed, ih, head_is_unit] <;>
        simp [weight, SupportSubset]
      intro h
      subst rest
      exact zero_supportSubset tail

theorem eligibleSites_complete {site allowed : Bits n} (unit : weight site = 1)
    (sub : SupportSubset site allowed) : site ∈ eligibleSites allowed :=
  eligibleSites_iff.mpr ⟨unit, sub⟩

theorem eligibleSites_sound {site allowed : Bits n} (member : site ∈ eligibleSites allowed) :
    weight site = 1 ∧ SupportSubset site allowed :=
  eligibleSites_iff.mp member

theorem eligibleSites_length (allowed : Bits n) : (eligibleSites allowed).length = weight allowed := by
  induction allowed with
  | nil => rfl
  | cons bit tail ih => cases bit <;> simp [eligibleSites, weight, ih, Nat.add_comm]

private theorem prefixed_nodup {sites : List (Bits n)} (h : sites.Nodup) :
    (sites.map (Bits.cons false)).Nodup := by
  induction sites with
  | nil => exact List.nodup_nil
  | cons site rest ih =>
    obtain ⟨absent, unique⟩ := List.nodup_cons.mp h
    exact List.nodup_cons.mpr ⟨fun member => absent ((mem_prefixed rest).mp member).2, ih unique⟩

theorem eligibleSites_nodup (allowed : Bits n) : (eligibleSites allowed).Nodup := by
  induction allowed with
  | nil => exact List.nodup_nil
  | cons bit tail ih =>
    cases bit with
    | false => exact prefixed_nodup ih
    | true =>
      rw [eligibleSites, List.nodup_cons, mem_prefixed]
      exact ⟨(fun h => by cases h.1), prefixed_nodup ih⟩

theorem oneSite_of_nonzero {value : Bits n} (nonempty : value ≠ zero n) :
    ∃ site : Bits n, weight site = 1 ∧ SupportSubset site value := by
  have positive : 0 < (eligibleSites value).length := by
    rw [eligibleSites_length]
    exact Nat.pos_of_ne_zero (fun h => nonempty ((weight_eq_zero_iff _).mp h))
  obtain ⟨site, member⟩ := List.exists_mem_of_length_pos positive
  exact ⟨site, eligibleSites_sound member⟩

end QECLang
