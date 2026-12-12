import QECLang.Fixtures
import QECLang.ExclusionFixtures
import QECLang.CoverageFixtures
import QECLang.MinimumFixtures
import QECLang.RedundantFixtures

def main : IO UInt32 := do
  let mut passed := true
  let fixtures := QECLang.Fixtures.cases ++ QECLang.ExclusionFixtures.cases ++
    QECLang.CoverageFixtures.cases ++ QECLang.MinimumFixtures.cases ++ QECLang.RedundantFixtures.cases
  for (name, result) in fixtures do
    IO.println s!"{if result then "PASS" else "FAIL"}: {name}"
    passed := passed && result
  return if passed then 0 else 1
