import InteractionIndex.Basic
import Mathlib.Algebra.BigOperators.Intervals
import Mathlib.Data.Int.Interval
import Mathlib.Data.Pi.Interval
import Mathlib.Order.Interval.Finset.Defs
import Mathlib.Tactic.GCongr
import Mathlib.Tactic.Ring

/-!
# Whole runs

`../INDEX_THEORY.md`, Theorem T4'. The knobs live on a grid: knob `k` takes the integers in `G k`. At step `t` a
controller may move every knob by at most `r`, the objective is `φ t`, and its best point is `m t`. The per-knob run
`xD` and the joint run `xJ` start at the same point, and each step starts where its own run stands.
-/

open Function Finset

namespace InteractionIndex

variable {K : Type*} [Fintype K] [DecidableEq K] {G : K → Set ℤ} {r ρ : ℤ} {α : ℝ}

/-- What one step from `x` can reach: every knob inside the grid and at most `r` from where it stands. -/
def Reach (G : K → Set ℤ) (r : ℤ) (x y : K → ℤ) : Prop :=
  ∀ k, y k ∈ G k ∧ |y k - x k| ≤ r

omit [Fintype K] [DecidableEq K] in
theorem Reach.refl {x : K → ℤ} (hr : 0 ≤ r) (hx : ∀ k, x k ∈ G k) : Reach G r x x :=
  fun k => ⟨hx k, by simpa using hr⟩

omit [Fintype K] in
/-- A step's reach is a product, so the remainder is defined everywhere in it. -/
theorem Reach.defined {x y : K → ℤ} (hr : 0 ≤ r) (hx : ∀ k, x k ∈ G k) (hy : Reach G r x y) :
    Defined (Reach G r x) x y := by
  refine ⟨hy, Reach.refl hr hx, fun k i => ?_⟩
  by_cases h : i = k
  · subst h
    simpa using hy i
  · simpa [update_of_ne h] using Reach.refl hr hx i

theorem reach_finite (x : K → ℤ) : {y | Defined (Reach G r x) x y}.Finite := by
  refine (Set.finite_Icc (fun k => x k - r) fun k => x k + r).subset fun y hy => ?_
  have hy' : Reach G r x y := Defined.point hy
  have h := fun k => abs_le.1 (hy' k).2
  exact ⟨fun k => show x k - r ≤ y k by linarith [(h k).1], fun k => show y k ≤ x k + r by linarith [(h k).2]⟩

omit [Fintype K] in
/-- Every value of a per-knob choice is reachable by itself, so their combination is reachable. -/
theorem IsPerKnob.reach {φ : (K → ℤ) → ℝ} {x d : K → ℤ} (h : IsPerKnob φ (Reach G r x) x d) : Reach G r x d :=
  fun k => by simpa using (h k).1 k

/-- The objective grows at least linearly around its best point `m`: `α` for every step that any knob is away. -/
def Grows (G : K → Set ℤ) (α : ℝ) (φ : (K → ℤ) → ℝ) (m : K → ℤ) : Prop :=
  ∀ x, (∀ k, x k ∈ G k) → ∀ k, α * |(x k : ℝ) - m k| ≤ φ x - φ m

omit [Fintype K] [DecidableEq K] in
theorem Grows.eq_of_le {φ : (K → ℤ) → ℝ} {m x : K → ℤ} (h : Grows G α φ m) (hα : 0 < α) (hx : ∀ k, x k ∈ G k)
    (hle : φ x ≤ φ m) : x = m := by
  funext k
  have h1 := h x hx k
  have h2 : |(x k : ℝ) - m k| ≤ 0 := by
    by_contra hpos
    have := mul_pos hα (not_le.1 hpos)
    linarith
  have h3 : (x k : ℝ) = m k := sub_eq_zero.1 (abs_eq_zero.1 (le_antisymm h2 (abs_nonneg _)))
  exact_mod_cast h3

omit [Fintype K] [DecidableEq K] in
theorem Grows.min {φ : (K → ℤ) → ℝ} {m x : K → ℤ} (h : Grows G α φ m) (hα : 0 < α) (hx : ∀ k, x k ∈ G k) :
    φ m ≤ φ x := by
  by_contra! hlt
  exact absurd (h.eq_of_le hα hx hlt.le) (by rintro rfl; exact lt_irrefl _ hlt)

omit [Fintype K] [DecidableEq K] in
/-- From within reach of the best point, the best point is the joint choice, and the only one. -/
theorem Grows.isJoint {φ : (K → ℤ) → ℝ} {m x : K → ℤ} (h : Grows G α φ m) (hα : 0 < α) (hm : ∀ k, m k ∈ G k)
    (hnear : ∀ k, |x k - m k| ≤ r) : IsJoint φ (Reach G r x) m :=
  ⟨fun k => ⟨hm k, by rw [abs_sub_comm]; exact hnear k⟩, fun _ hy => h.min hα fun k => (hy k).1⟩

omit [Fintype K] [DecidableEq K] in
theorem Grows.joint_eq {φ : (K → ℤ) → ℝ} {m x j : K → ℤ} (h : Grows G α φ m) (hα : 0 < α) (hm : ∀ k, m k ∈ G k)
    (hnear : ∀ k, |x k - m k| ≤ r) (hj : IsJoint φ (Reach G r x) j) : j = m :=
  h.eq_of_le hα (fun k => (hj.1 k).1) (hj.2 m (h.isJoint hα hm hnear).1)

/-- One per-knob step from within reach: it loses at most the index of its own decision. -/
theorem Grows.per_knob_step {φ : (K → ℤ) → ℝ} {m x d : K → ℤ} (h : Grows G α φ m) (hα : 0 < α) (hr : 0 ≤ r)
    (hm : ∀ k, m k ∈ G k) (hx : ∀ k, x k ∈ G k) (hnear : ∀ k, |x k - m k| ≤ r)
    (hd : IsPerKnob φ (Reach G r x) x d) :
    0 ≤ φ d - φ m ∧ φ d - φ m ≤ index φ (Reach G r x) x := by
  have hj := h.isJoint hα hm hnear
  have h1 := per_knob_loss (reach_finite x) hd hj (hd.reach.defined hr hx) (Reach.defined hr hx hj.1)
  exact ⟨h1.1, h1.2.1.trans h1.2.2⟩

omit [Fintype K] [DecidableEq K] in
/-- A loss of at most `α (r - ρ)` leaves every knob within `r - ρ` of the best point, so within `r` of the next. -/
theorem Grows.stays_near {φ : (K → ℤ) → ℝ} {m m' d : K → ℤ} (h : Grows G α φ m) (hα : 0 < α)
    (hd : ∀ k, d k ∈ G k) (hloss : φ d - φ m ≤ α * ((r : ℝ) - ρ)) (hdrift : ∀ k, |m' k - m k| ≤ ρ) (k : K) :
    |d k - m' k| ≤ r := by
  have h1 : |(d k : ℝ) - m k| ≤ (r : ℝ) - ρ := le_of_mul_le_mul_left ((h d hd k).trans hloss) hα
  have h2 : |d k - m k| ≤ r - ρ := by exact_mod_cast h1
  have h3 : d k - m' k = d k - m k - (m' k - m k) := by ring
  rw [h3]
  exact (abs_sub _ _).trans (by linarith [hdrift k])

/-- **Theorem T4' (whole runs).** The best point moves by at most `ρ ≤ r` a step, the objective grows by at least `α`
for every step away from it, and within reach of it no decision has an index above `α (r - ρ)`. Then the per-knob
run never loses reach of the best point, every step of it loses at most the index of its own decision, and the joint
run stands on the best point after every step. -/
theorem per_knob_run {φ : ℕ → (K → ℤ) → ℝ} {m xD xJ : ℕ → K → ℤ} (hα : 0 < α) (hρ : 0 ≤ ρ) (hρr : ρ ≤ r)
    (hm : ∀ t k, m t k ∈ G k) (hgrow : ∀ t, Grows G α (φ t) (m t)) (hdrift : ∀ t k, |m (t + 1) k - m t k| ≤ ρ)
    (hsmall : ∀ t x, (∀ k, x k ∈ G k) → (∀ k, |x k - m t k| ≤ r) →
      index (φ t) (Reach G r x) x ≤ α * ((r : ℝ) - ρ))
    (hstart : xJ 0 = xD 0) (hgrid : ∀ k, xD 0 k ∈ G k) (hnear : ∀ k, |xD 0 k - m 0 k| ≤ r)
    (hD : ∀ t, IsPerKnob (φ t) (Reach G r (xD t)) (xD t) (xD (t + 1)))
    (hJ : ∀ t, IsJoint (φ t) (Reach G r (xJ t)) (xJ (t + 1))) (t : ℕ) :
    (∀ k, |xD t k - m t k| ≤ r) ∧ xJ (t + 1) = m t ∧ 0 ≤ φ t (xD (t + 1)) - φ t (m t) ∧
      φ t (xD (t + 1)) - φ t (m t) ≤ index (φ t) (Reach G r (xD t)) (xD t) := by
  have hr : 0 ≤ r := hρ.trans hρr
  have hinv : ∀ t, (∀ k, xD t k ∈ G k) ∧ (∀ k, |xD t k - m t k| ≤ r) ∧ ∀ k, |xJ t k - m t k| ≤ r := by
    intro t
    induction t with
    | zero => exact ⟨hgrid, hnear, by rw [hstart]; exact hnear⟩
    | succ t ih =>
      obtain ⟨h1, h2, h3⟩ := ih
      have hstep := (hgrow t).per_knob_step hα hr (hm t) h1 h2 (hD t)
      have hin : ∀ k, xD (t + 1) k ∈ G k := fun k => ((hD t).reach k).1
      refine ⟨hin, (hgrow t).stays_near hα hin (hstep.2.trans (hsmall t _ h1 h2)) (hdrift t), fun k => ?_⟩
      rw [(hgrow t).joint_eq hα (hm t) h3 (hJ t), abs_sub_comm]
      exact (hdrift t k).trans hρr
  obtain ⟨h1, h2, h3⟩ := hinv t
  have hstep := (hgrow t).per_knob_step hα hr (hm t) h1 h2 (hD t)
  exact ⟨h2, (hgrow t).joint_eq hα (hm t) h3 (hJ t), hstep.1, hstep.2⟩

/-- **Theorem T4', summed.** Over `T` steps per-knob control loses at most the sum of its own decisions' indexes. -/
theorem per_knob_run_sum {φ : ℕ → (K → ℤ) → ℝ} {m xD xJ : ℕ → K → ℤ} (hα : 0 < α) (hρ : 0 ≤ ρ) (hρr : ρ ≤ r)
    (hm : ∀ t k, m t k ∈ G k) (hgrow : ∀ t, Grows G α (φ t) (m t)) (hdrift : ∀ t k, |m (t + 1) k - m t k| ≤ ρ)
    (hsmall : ∀ t x, (∀ k, x k ∈ G k) → (∀ k, |x k - m t k| ≤ r) →
      index (φ t) (Reach G r x) x ≤ α * ((r : ℝ) - ρ))
    (hstart : xJ 0 = xD 0) (hgrid : ∀ k, xD 0 k ∈ G k) (hnear : ∀ k, |xD 0 k - m 0 k| ≤ r)
    (hD : ∀ t, IsPerKnob (φ t) (Reach G r (xD t)) (xD t) (xD (t + 1)))
    (hJ : ∀ t, IsJoint (φ t) (Reach G r (xJ t)) (xJ (t + 1))) (T : ℕ) :
    0 ≤ ∑ t ∈ range T, (φ t (xD (t + 1)) - φ t (xJ (t + 1))) ∧
      ∑ t ∈ range T, (φ t (xD (t + 1)) - φ t (xJ (t + 1))) ≤
        ∑ t ∈ range T, index (φ t) (Reach G r (xD t)) (xD t) := by
  have h := fun t => per_knob_run hα hρ hρr hm hgrow hdrift hsmall hstart hgrid hnear hD hJ t
  constructor
  · exact sum_nonneg fun t _ => by rw [(h t).2.1]; exact (h t).2.2.1
  · exact sum_le_sum fun t _ => by rw [(h t).2.1]; exact (h t).2.2.2

end InteractionIndex
