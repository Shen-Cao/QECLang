import QECLang.CoverageColumns

namespace QECLang.Coverage

def checkCapacity (rows : Demands n) (allowed : Bits n) (cap : Nat) : Bool :=
  capacityScan cap allowed rows

def checkCut (rows : Demands n) (allowed : Bits n) (cap radius : Nat) : Bool :=
  checkCapacity rows allowed cap && decide (radius * cap < price rows)

def checkChild (rows : Demands n) (allowed site : Bits n) (cap radius : Nat) : Bool :=
  checkCapacity rows allowed cap &&
  (decide (site ∈ eligibleSites allowed) &&
   decide ((radius - 1) * cap + paid site rows < price rows))

theorem checkCapacity_sound {rows : Demands n} {allowed : Bits n} {cap : Nat}
    (checked : checkCapacity rows allowed cap = true) : Capacity rows allowed cap := by
  exact capacityScan_sound checked

/-- No allowed word within the radius can satisfy the listed odd parity demands. -/
theorem checkCut_sound {rows : Demands n} {allowed : Bits n} {cap radius : Nat}
    (checked : checkCut rows allowed cap radius = true) (value : Bits n)
    (sub : SupportSubset value allowed) (hw : weight value ≤ radius) :
    ¬ Satisfies value rows := by
  intro sat
  obtain ⟨capacity, excess⟩ := Bool.and_eq_true_iff.mp checked
  have bound := paid_le (checkCapacity_sound capacity) value sub radius hw
  rw [paid_of_satisfies sat] at bound
  exact Nat.not_lt_of_ge bound (of_decide_eq_true excess)

/-- The stricter child test only excludes words containing the proposed site. -/
theorem checkChild_sound {rows : Demands n} {allowed site : Bits n} {cap radius : Nat}
    (checked : checkChild rows allowed site cap radius = true) (value : Bits n)
    (sub : SupportSubset value allowed) (hw : weight value ≤ radius)
    (containsSite : SupportSubset site value) : ¬ Satisfies value rows := by
  intro sat
  obtain ⟨capacity, child⟩ := Bool.and_eq_true_iff.mp checked
  obtain ⟨member, excess⟩ := Bool.and_eq_true_iff.mp child
  have one := (eligibleSites_sound (of_decide_eq_true member)).1
  have bound := paid_le_child (checkCapacity_sound capacity) value sub radius hw
    one containsSite
  rw [paid_of_satisfies sat] at bound
  exact Nat.not_lt_of_ge bound (of_decide_eq_true excess)

end QECLang.Coverage
