import InteractionIndex.Basic
import Mathlib.Data.Fintype.BigOperators
import Mathlib.Data.Fintype.Pi
import Mathlib.Tactic.GCongr
import Mathlib.Tactic.NormNum
import Mathlib.Tactic.Positivity

/-!
# Estimating the index by sampling

`../INDEX_THEORY.md`, Proposition T5. `α` holds the points where the remainder is defined and `R` gives their
remainders. Drawing `m` points uniformly with replacement makes every `m`-tuple equally likely, so a probability is
the share of the tuples `Fin m → α`. The quantile index is `hi - lo`, with `hi` the ⌈0.05 n⌉-th largest and `lo`
the ⌈0.05 n⌉-th smallest value of `R`: at least a twentieth of the points reach `hi`, and at least a twentieth `lo`.
-/

open Finset

namespace InteractionIndex

variable {α : Type*} [Fintype α] [DecidableEq α]

/-- Of all `m`-tuples, at most a share `(1 - p) ^ m` misses a set that holds a share `p` of the points. -/
theorem card_miss_le (S : Finset α) (m : ℕ) {p : ℝ} (hS : p * Fintype.card α ≤ #S) :
    (#{s : Fin m → α | ∀ i, s i ∉ S} : ℝ) ≤ ((1 - p) * Fintype.card α) ^ m := by
  have hset : ({s : Fin m → α | ∀ i, s i ∉ S} : Finset (Fin m → α)) = Fintype.piFinset fun _ => Sᶜ := by
    ext s
    simp [Fintype.mem_piFinset]
  have hcard : (#(Sᶜ) : ℝ) = Fintype.card α - #S := by
    rw [card_compl, Nat.cast_sub (card_le_univ S)]
  rw [hset, Fintype.card_piFinset]
  simp only [prod_const, card_univ, Fintype.card_fin, Nat.cast_pow]
  refine pow_le_pow_left₀ (Nat.cast_nonneg _) ?_ m
  rw [hcard]
  linarith

/-- **Proposition T5.** The range of `m` sampled remainders reaches the quantile index `hi - lo` with probability at
least `1 - 2 (0.95) ^ m`. -/
theorem sampled_range [Nonempty α] (R : α → ℝ) (hi lo : ℝ) (m : ℕ)
    (hhi : (1 / 20 : ℝ) * Fintype.card α ≤ #{x | hi ≤ R x}) (hlo : (1 / 20 : ℝ) * Fintype.card α ≤ #{x | R x ≤ lo}) :
    1 - 2 * (19 / 20 : ℝ) ^ m ≤
      (#{s : Fin m → α | ∃ a b, hi - lo ≤ R (s a) - R (s b)} : ℝ) / (Fintype.card α : ℝ) ^ m := by
  set n : ℝ := (Fintype.card α : ℝ) with hn
  have hpos : 0 < n := by
    rw [hn]
    exact_mod_cast Fintype.card_pos
  let hit : Finset (Fin m → α) := {s | ∃ a b, hi - lo ≤ R (s a) - R (s b)}
  let missHi : Finset (Fin m → α) := {s | ∀ i, s i ∉ ({x | hi ≤ R x} : Finset α)}
  let missLo : Finset (Fin m → α) := {s | ∀ i, s i ∉ ({x | R x ≤ lo} : Finset α)}
  have hcover : (univ : Finset (Fin m → α)) ⊆ hit ∪ (missHi ∪ missLo) := by
    intro s _
    by_cases h1 : s ∈ missHi
    · simp [h1]
    by_cases h2 : s ∈ missLo
    · simp [h2]
    simp only [missHi, missLo, mem_filter, mem_univ, true_and, not_forall, not_not] at h1 h2
    obtain ⟨a, ha⟩ := h1
    obtain ⟨b, hb⟩ := h2
    refine mem_union_left _ ?_
    simp only [hit, mem_filter, mem_univ, true_and]
    exact ⟨a, b, by linarith⟩
  have hcount : n ^ m ≤ #hit + (#missHi + #missLo) := by
    have h := (card_le_card hcover).trans ((card_union_le _ _).trans (Nat.add_le_add_left (card_union_le _ _) _))
    rw [card_univ, Fintype.card_fun, Fintype.card_fin] at h
    rw [hn]
    exact_mod_cast h
  have h1 : (#missHi : ℝ) ≤ ((1 - 1 / 20) * n) ^ m := card_miss_le _ m hhi
  have h2 : (#missLo : ℝ) ≤ ((1 - 1 / 20) * n) ^ m := card_miss_le _ m hlo
  have hshare : ((1 - 1 / 20) * n) ^ m = (19 / 20 : ℝ) ^ m * n ^ m := by
    rw [mul_pow]
    norm_num
  rw [le_div_iff₀ (pow_pos hpos m)]
  rw [hshare] at h1 h2
  change (1 - 2 * (19 / 20 : ℝ) ^ m) * n ^ m ≤ #hit
  nlinarith [h1, h2, hcount]

/-- With 59 draws that probability is at least 0.903. -/
theorem fifty_nine_draws : (0.903 : ℝ) ≤ 1 - 2 * (19 / 20 : ℝ) ^ 59 := by
  norm_num

end InteractionIndex
