import QECLang.ExclusionChecker

namespace QECLang.ExclusionFixtures

private def rows : List (Bits 4) :=
  [.cons true (.cons true (.cons false (.cons false .nil))),
   .cons false (.cons false (.cons true (.cons true .nil)))]

/-- The four-site cycle is the sum of both generators. -/
theorem pair_cover : checkExclusion rows rows 4 [[0], [1]] = true := by decide

theorem every_cycle_trivial (e : Bits 4) (h : Orthogonal rows e) : InSpan rows e :=
  checkExclusion_sound pair_cover e (weight_le_width e) h

example : checkExclusion rows rows 4 [[0]] = false := by decide
example : checkExclusion rows rows 4 [[0], [2]] = false := by decide

def cases : List (String × Bool) :=
  [("complete two-generator exclusion", checkExclusion rows rows 4 [[0], [1]]),
   ("missing stabilizer rejected", !(checkExclusion rows rows 4 [[0]])),
   ("invalid generator index rejected", !(checkExclusion rows rows 4 [[0], [2]]))]

end QECLang.ExclusionFixtures
