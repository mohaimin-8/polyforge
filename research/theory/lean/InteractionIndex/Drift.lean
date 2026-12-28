import InteractionIndex.Run
import Mathlib.Algebra.BigOperators.Fin
import Mathlib.Tactic.FinCases
import Mathlib.Tactic.NormNum
import Mathlib.Tactic.Positivity

/-!
# No bound over a whole run by the summed index alone

`../INDEX_THEORY.md`, the counterexample to the plan's conjecture. Two knobs on the grid of the integers, steps of at
most 1. The best point `(-t, -t)` moves by one diagonal step per step. The objective of step 0 has a valley along the
diagonal; from step 1 on the objective is additive, so no decision has any interaction. Per-knob search misses the
diagonal move once, at step 0, stays one step behind for ever, and pays 2 at every step.
-/

open Function Finset

namespace InteractionIndex.Drift

/-- The whole grid of the integers. -/
def grid : Fin 2 → Set ℤ := fun _ => Set.univ

/-- The best point of step `t`. -/
def best (t : ℕ) : Fin 2 → ℤ := fun _ => -(t : ℤ)

/-- The objective of step `t`. -/
noncomputable def cost (t : ℕ) (x : Fin 2 → ℤ) : ℝ :=
  |(x 0 : ℝ) + t| + |(x 1 : ℝ) + t| + if t = 0 then 1.01 * |(x 0 : ℝ) - x 1| else 0

/-- The per-knob run: it stays at `(1, 1)` at step 0 and is one diagonal step behind from then on. -/
def perKnob : ℕ → Fin 2 → ℤ
  | 0 => fun _ => 1
  | t + 1 => fun _ => 1 - (t : ℤ)

/-- The joint run: it stands on the best point after every step. -/
def joint : ℕ → Fin 2 → ℤ
  | 0 => fun _ => 1
  | t + 1 => best t

theorem reach_iff {x y : Fin 2 → ℤ} : Reach grid 1 x y ↔ ∀ k, |y k - x k| ≤ 1 := by
  simp [Reach, grid]

theorem cost_best (t : ℕ) : cost t (best t) = 0 := by
  simp [cost, best]

theorem cost_nonneg (t : ℕ) (x : Fin 2 → ℤ) : 0 ≤ cost t x := by
  unfold cost
  split_ifs <;> positivity

/-- The objective grows by at least 1 for every step away from the best point. -/
theorem cost_grows (t : ℕ) : Grows grid 1 (cost t) (best t) := by
  intro x _ k
  rw [cost_best, sub_zero, one_mul]
  have h0 := abs_nonneg ((x 0 : ℝ) + t)
  have h1 := abs_nonneg ((x 1 : ℝ) + t)
  have h2 : (0 : ℝ) ≤ if t = 0 then 1.01 * |(x 0 : ℝ) - x 1| else 0 := by split_ifs <;> positivity
  fin_cases k <;> simp only [best, cost, Fin.zero_eta, Fin.mk_one, Int.cast_neg, Int.cast_natCast, sub_neg_eq_add] <;>
    linarith

/-- The best point moves by one grid step per step. -/
theorem best_moves (t : ℕ) (k : Fin 2) : |best (t + 1) k - best t k| ≤ 1 := by
  simp [best]

theorem joint_run (t : ℕ) : IsJoint (cost t) (Reach grid 1 (joint t)) (joint (t + 1)) := by
  refine ⟨reach_iff.2 fun k => ?_, fun y _ => ?_⟩
  · cases t with
    | zero => simp [joint, best]
    | succ t => simpa [joint] using best_moves t k
  · change cost t (best t) ≤ cost t y
    rw [cost_best]
    exact cost_nonneg t y

theorem perKnob_run (t : ℕ) : IsPerKnob (cost t) (Reach grid 1 (perKnob t)) (perKnob t) (perKnob (t + 1)) := by
  intro k
  cases t with
  | zero =>
    have hstay : update (perKnob 0) k (perKnob (0 + 1) k) = perKnob 0 := by
      funext i
      by_cases h : i = k <;> simp [perKnob, h]
    rw [hstay]
    refine ⟨reach_iff.2 fun i => by simp, fun v _ => ?_⟩
    have h1 : (1 : ℝ) ≤ |(v : ℝ)| + 1.01 * |(v : ℝ) - 1| := by
      have ha := abs_add_le (v : ℝ) (1 - v)
      have hb : |(1 : ℝ) - v| = |(v : ℝ) - 1| := abs_sub_comm _ _
      have hc := abs_nonneg ((v : ℝ) - 1)
      rw [add_sub_cancel, abs_one] at ha
      linarith
    have h2 : |(1 : ℝ) - v| = |(v : ℝ) - 1| := abs_sub_comm _ _
    fin_cases k <;> simp [cost, perKnob, h2] <;> linarith
  | succ t =>
    refine ⟨reach_iff.2 fun i => ?_, fun v hv => ?_⟩
    · by_cases h : i = k
      · subst h
        rw [update_self]
        have hstep : perKnob (t + 1 + 1) i - perKnob (t + 1) i = -1 := by
          change (1 : ℤ) - ((t + 1 : ℕ) : ℤ) - (1 - (t : ℤ)) = -1
          push_cast
          ring
        rw [hstep]
        norm_num
      · simp [perKnob, update_of_ne h]
    · have hstep : |v - (1 - (t : ℤ))| ≤ 1 := by simpa [perKnob] using reach_iff.1 hv k
      have hlow : (1 : ℝ) ≤ (v : ℝ) + (t + 1) := by
        have := (abs_le.1 hstep).1
        have h' : (1 : ℤ) ≤ v + (t + 1) := by linarith
        exact_mod_cast h'
      have habs : (1 : ℝ) ≤ |(v : ℝ) + (t + 1)| := hlow.trans (le_abs_self _)
      have hown : |(1 : ℝ) - (t + 1) + (t + 1)| = 1 := by norm_num
      fin_cases k <;> simp [cost, perKnob] <;> linarith

/-- The remainder of step 0 at the start comes from the valley alone. -/
theorem remainder_start (x : Fin 2 → ℤ) : remainder (cost 0) (perKnob 0) x =
    1.01 * (|(x 0 : ℝ) - x 1| - |(x 0 : ℝ) - 1| - |(x 1 : ℝ) - 1|) := by
  have h : |(1 : ℝ) - x 1| = |(x 1 : ℝ) - 1| := abs_sub_comm _ _
  have hstart : ∀ i, perKnob 0 i = 1 := fun _ => rfl
  simp only [remainder, effect, cost, Fin.sum_univ_two, update_self, update_zero_one, update_one_zero, hstart,
    ↓reduceIte, Nat.cast_zero, add_zero, Int.cast_one, sub_self, abs_zero, abs_one, h]
  ring

/-- The decision at step 0 has the index 2.02. -/
theorem index_start : index (cost 0) (Reach grid 1 (perKnob 0)) (perKnob 0) = 2.02 := by
  have hdef : ∀ x, Defined (Reach grid 1 (perKnob 0)) (perKnob 0) x ↔ ∀ k, |x k - 1| ≤ 1 := by
    intro x
    refine ⟨fun h => by simpa [perKnob] using reach_iff.1 h.point, fun h => ?_⟩
    exact Reach.defined zero_le_one (fun _ => trivial) (reach_iff.2 (by simpa [perKnob] using h))
  have hmax : IsGreatest (remainder (cost 0) (perKnob 0) '' {x | Defined (Reach grid 1 (perKnob 0)) (perKnob 0) x})
      0 := by
    refine ⟨⟨perKnob 0, (hdef _).2 (by simp [perKnob]), remainder_self _ _⟩, ?_⟩
    rintro _ ⟨x, -, rfl⟩
    rw [remainder_start]
    have h := abs_sub_le (x 0 : ℝ) 1 (x 1)
    have h' : |(1 : ℝ) - x 1| = |(x 1 : ℝ) - 1| := abs_sub_comm _ _
    linarith
  have hmin : IsLeast (remainder (cost 0) (perKnob 0) '' {x | Defined (Reach grid 1 (perKnob 0)) (perKnob 0) x})
      (-2.02) := by
    refine ⟨⟨fun _ => 0, (hdef _).2 (by simp), by rw [remainder_start]; norm_num⟩, ?_⟩
    rintro _ ⟨x, hx, rfl⟩
    rw [remainder_start]
    have h0 : |(x 0 : ℝ) - 1| ≤ 1 := by exact_mod_cast (hdef x).1 hx 0
    have h1 : |(x 1 : ℝ) - 1| ≤ 1 := by exact_mod_cast (hdef x).1 hx 1
    have h2 := abs_nonneg ((x 0 : ℝ) - x 1)
    linarith
  rw [index, hmax.csSup_eq, hmin.csInf_eq]
  norm_num

/-- From step 1 on the objective is additive and the index is 0. -/
theorem index_later (t : ℕ) :
    index (cost (t + 1)) (Reach grid 1 (perKnob (t + 1))) (perKnob (t + 1)) = 0 := by
  have hzero : ∀ x, remainder (cost (t + 1)) (perKnob (t + 1)) x = 0 := by
    intro x
    simp only [remainder, effect, cost, Fin.sum_univ_two, update_self, update_zero_one, update_one_zero,
      ite_eq_right (Nat.succ_ne_zero t)]
    ring
  have himage : remainder (cost (t + 1)) (perKnob (t + 1)) ''
      {x | Defined (Reach grid 1 (perKnob (t + 1))) (perKnob (t + 1)) x} = {0} := by
    ext v
    constructor
    · rintro ⟨x, -, rfl⟩
      exact hzero x
    · rintro rfl
      exact ⟨perKnob (t + 1), defined_self (Reach.refl zero_le_one fun _ => trivial), hzero _⟩
  rw [index, himage, csSup_singleton, csInf_singleton, sub_self]

/-- What the per-knob run pays beyond the joint run at every step. -/
theorem excess_step (t : ℕ) : cost t (perKnob (t + 1)) - cost t (joint (t + 1)) = 2 := by
  change cost t (perKnob (t + 1)) - cost t (best t) = 2
  rw [cost_best]
  simp only [cost, perKnob, Int.cast_sub, Int.cast_one, Int.cast_natCast, sub_add_cancel, abs_one, sub_self, abs_zero,
    mul_zero, ite_self]
  norm_num

/-- Over `T ≥ 1` steps the excess is `2 T` and the summed index 2.02. -/
theorem excess_and_index (T : ℕ) :
    ∑ t ∈ range (T + 1), (cost t (perKnob (t + 1)) - cost t (joint (t + 1))) = 2 * (T + 1) ∧
      ∑ t ∈ range (T + 1), index (cost t) (Reach grid 1 (perKnob t)) (perKnob t) = 2.02 := by
  constructor
  · simp only [excess_step, sum_const, card_range, nsmul_eq_mul]
    push_cast
    ring
  · rw [sum_range_succ', index_start]
    simp [index_later]

/-- **No constant works.** In this one run, whose best point moves within reach and whose objectives grow by at least
1 per step away from it, the excess of per-knob search exceeds every multiple of the summed index. -/
theorem no_bound_by_summed_index (C : ℝ) : ∃ T : ℕ,
    C * ∑ t ∈ range T, index (cost t) (Reach grid 1 (perKnob t)) (perKnob t) <
      ∑ t ∈ range T, (cost t (perKnob (t + 1)) - cost t (joint (t + 1))) := by
  obtain ⟨n, hn⟩ := exists_nat_gt (C * 2.02 / 2)
  refine ⟨n + 1, ?_⟩
  rw [(excess_and_index n).1, (excess_and_index n).2]
  linarith

end InteractionIndex.Drift
