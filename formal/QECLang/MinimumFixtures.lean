import QECLang.MinimumCorrection

namespace QECLang.MinimumFixtures
open Coverage Minimum

private def a : Bits 2 := .cons true (.cons false .nil)
private def b : Bits 2 := .cons false (.cons true .nil)
private def both : Bits 2 := .cons true (.cons true .nil)
private def full : Demands 2 := [(a, 1), (b, 1)]
private def singlePrice : Demands 2 := [(a, 1), (b, 0)]
private def goal := [true, true]
private def parity := some [0, 1]

theorem direct : checkMinimum full goal both 1 none = true := by decide
theorem strengthened : checkMinimum singlePrice goal both 1 parity = true := by decide
theorem certified : IsMinimum (checks singlePrice) goal both := checkMinimum_sound strengthened
example : checkMinimum full [false, false] (zero 2) 1 none = true := by decide
example : checkMinimum singlePrice goal both 1 none = false := by decide
example : checkMinimum singlePrice goal both 1 (some [0]) = false := by decide
example : checkMinimum singlePrice goal both 1 (some [1, 0]) = false := by decide
example : checkMinimum singlePrice goal both 1 (some [0, 1, 2]) = false := by decide
example : checkMinimum singlePrice [true, false] both 1 parity = false := by decide
example : checkMinimum [(a, 1), (a, 1)] goal a 1 none = false := by decide
example : checkMinimum [(ones 3, 1)] [true] (ones 3) 1 (some [0]) = false := by decide

def cases : List (String × Bool) :=
  [("minimum correction from direct capacity", checkMinimum full goal both 1 none),
   ("minimum correction using parity", checkMinimum singlePrice goal both 1 parity),
   ("missing parity proof rejected", !(checkMinimum singlePrice goal both 1 none)),
   ("bad all-ones witness rejected", !(checkMinimum singlePrice goal both 1 (some [0]))),
   ("wrong measured syndrome rejected", !(checkMinimum singlePrice [true, false] both 1 parity)),
   ("overloaded minimum price rejected", !(checkMinimum [(a, 1), (a, 1)] goal a 1 none))]

end QECLang.MinimumFixtures
