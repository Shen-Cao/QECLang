import QECLang.CoverageChecker

namespace QECLang.CoverageFixtures
open Coverage

private def a : Bits 2 := .cons true (.cons false .nil)
private def b : Bits 2 := .cons false (.cons true .nil)
private def both : Bits 2 := .cons true (.cons true .nil)
private def rows : Demands 2 := [(a, 1), (b, 1)]

theorem node : checkCut rows both 1 1 = true := by decide

theorem node_excluded (e : Bits 2) (sub : SupportSubset e both) (small : weight e ≤ 1) :
    ¬ Satisfies e rows :=
  checkCut_sound node e sub small

theorem skip : checkChild [(a, 1)] both b 1 1 = true := by decide

theorem child_excluded (e : Bits 2) (sub : SupportSubset e both)
    (small : weight e ≤ 1) (containsB : SupportSubset b e) :
    ¬ Satisfies e [(a, 1)] :=
  checkChild_sound skip e sub small containsB

example : checkCut rows both 1 2 = false := by decide
example : checkCut [(a, 2)] both 1 1 = false := by decide
example : checkCut [(a, 1)] both 1 1 = false := by decide
example : checkChild [(a, 1)] both a 1 1 = false := by decide
example : checkChild [(a, 1)] a b 1 1 = false := by decide
example : checkChild rows both both 1 1 = false := by decide
example : checkChild rows both (zero 2) 1 1 = false := by decide

def cases : List (String × Bool) :=
  [("coverage node exclusion", checkCut rows both 1 1),
   ("coverage child exclusion", checkChild [(a, 1)] both b 1 1),
   ("coverage equality rejected", !(checkCut rows both 1 2)),
   ("overloaded site rejected", !(checkCut [(a, 2)] both 1 1)),
   ("feasible child retained", !(checkChild [(a, 1)] both a 1 1)),
   ("multi-site child rejected", !(checkChild rows both both 1 1))]

end QECLang.CoverageFixtures
