import QECLang.RankChecker

namespace QECLang.RankFixtures
open BinaryRank

/- Hand-written in column order, beginning with column zero. -/
def a : Raw := ⟨4, [[false,true,true,true], [true,false,true,false], [true,true,false,true]]⟩
def u : Raw := ⟨2, [[true,true], [true,false], [false,true]]⟩
def v : Raw := ⟨4, [[true,false,true,false], [true,true,false,true]]⟩
def w : Raw := ⟨3, [[true,false,true], [true,true,false]]⟩
def z : Raw := ⟨2, [[true,false], [true,true], [false,false], [false,false]]⟩

theorem accepted : BinaryRank.checkRaw 3 4 2 a u v w z = true := by decide
theorem asymmetric : rankOf 3 4 a = some 2 := checkRaw_rank accepted

private def changedW : Raw := ⟨3, [[false,false,true], [true,true,false]]⟩
private def changedZ : Raw := ⟨2, [[false,false], [true,true], [false,false], [false,false]]⟩
private def reversedA : Raw := ⟨4, [[true,true,true,false], [false,true,false,true], [true,false,true,true]]⟩
private def wrongRow : Raw := ⟨3, [[true,false], [true,true,false]]⟩
private def empty (n : Nat) : Raw := ⟨n, []⟩
private def threeByZero : Raw := ⟨0, [[], [], []]⟩
private def emptyCheck (b : Raw) :=
  BinaryRank.checkRaw 0 3 0 (empty 3) (empty 0) b (empty 0) threeByZero

theorem emptyAccepted : BinaryRank.checkRaw 0 3 0 (empty 3) (empty 0) (empty 3)
    (empty 0) threeByZero = true := by decide
theorem zeroRank : rankOf 0 3 (empty 3) = some 0 := checkRaw_rank emptyAccepted

private def duplicate : Raw := ⟨3, [[true,false,true], [true,false,true], [false,false,false]]⟩
private def oneU : Raw := ⟨1, [[true], [true], [false]]⟩
private def oneV : Raw := ⟨3, [[true,false,true]]⟩
private def oneW : Raw := ⟨3, [[true,false,false]]⟩
private def oneZ : Raw := ⟨1, [[true], [false], [false]]⟩

theorem duplicateAccepted : BinaryRank.checkRaw 3 3 1 duplicate oneU oneV oneW oneZ = true :=
  by decide
theorem duplicateRank : rankOf 3 3 duplicate = some 1 := checkRaw_rank duplicateAccepted

def cases : List (String × Bool) :=
  [("rank two asymmetric", BinaryRank.checkRaw 3 4 2 a u v w z),
   ("rank zero empty axis", emptyCheck (empty 3)),
   ("rank one redundant", BinaryRank.checkRaw 3 3 1 duplicate oneU oneV oneW oneZ),
   ("rank wrong W", !(BinaryRank.checkRaw 3 4 2 a u v changedW z)),
   ("rank wrong Z", !(BinaryRank.checkRaw 3 4 2 a u v w changedZ)),
   ("rank reversed columns of A", !(BinaryRank.checkRaw 3 4 2 reversedA u v w z)),
   ("rank wrong row length", !(BinaryRank.checkRaw 3 4 2 a u v wrongRow z)),
   ("rank missing row", !(BinaryRank.checkRaw 3 4 2 a ⟨2, u.data.tail⟩ v w z)),
   ("rank empty width mismatch", !(emptyCheck (empty 4))),
   ("rank false claim", !(BinaryRank.checkRaw 3 4 1 a u v w z))]

theorem fixtures : cases.all Prod.snd = true := by decide
end QECLang.RankFixtures
