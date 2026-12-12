import QECLang.RedundantMinimum

namespace QECLang.RedundantFixtures
open Coverage Minimum

private def row (a b c d : Bool) : Bits 4 := .cons a (.cons b (.cons c (.cons d .nil)))
private def first := row true false false false
private def originalPriced : Demands 4 :=
  [(first, 1), (row true true false true, 0), (row false false true true, 0)]
private def original := checks originalPriced
private def priced : Demands 4 := originalPriced ++ [(row false true false true, 1)]
private def target := [true, false, false]
private def extended := target ++ [true]
private def candidate := row true true false false

theorem accepted :
    checkRedundant original [[0, 1]] priced target extended candidate 1 none = true := by decide
theorem certified : IsMinimum original target candidate := checkRedundant_sound accepted

private def test (indices : List Nat) :=
  checkRedundant original [indices] priced target extended candidate 1 none

example : test [1, 0] = false := by decide
example : test [0, 0, 1] = false := by decide
example : test [0, 3] = false := by decide
example : test [0, 2] = false := by decide
example : checkRedundant original [] priced target extended candidate 1 none = false := by decide
example : checkRedundant original [[0, 1]] priced target extended candidate 0 none = false := by decide
example : checkRedundant original [[0, 1]] priced target extended candidate 1 (some [0]) = false :=
  by decide

-- An independent extra equation would exclude the cheaper first-site correction.
private def independent : Demands 4 := [(first, 1), (row false true false false, 1)]
example : checkMinimum independent [true, true] candidate 1 none = true := by decide
example : syndrome [first] first = [true] ∧ weight first < weight candidate := by decide
private def forged := checkRedundant [first] [[0]] independent [true] [true, true] candidate 1 none
example : forged = false := by decide

def cases : List (String × Bool) :=
  [("minimum transfers from a row XOR", test [0, 1]),
   ("out-of-order row indices rejected", !(test [1, 0])),
   ("repeated row index rejected", !(test [0, 0, 1])),
   ("out-of-range row index rejected", !(test [0, 3])),
   ("mismatched row XOR rejected", !(test [0, 2])),
   ("independent extra equation rejected", !forged),
   ("wrong original syndrome rejected",
    !(checkRedundant original [[0, 1]] priced [false, false, false] extended candidate 1 none)),
   ("wrong extended syndrome rejected",
    !(checkRedundant original [[0, 1]] priced target (target ++ [false]) candidate 1 none))]

end QECLang.RedundantFixtures
