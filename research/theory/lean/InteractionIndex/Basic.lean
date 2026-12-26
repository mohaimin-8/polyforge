import Mathlib.Algebra.Order.Archimedean.Real.Basic
import Mathlib.Algebra.Order.BigOperators.Group.Finset
import Mathlib.Basic.Finite.Prod
import Mathlib.Data.Set.Finite.Lattice
import Mathlib.Data.Set.Finite.Lemmas
import Mathlib.Tactic.Linarith

/-!
# The interaction index: one decision

`../INDEX_THEORY.md`, Setting and Theorems 1 and 2. A decision sets the knobs `k : K`; knob `k` takes a value in
`V k`. The objective `φ` gives every point a real number and `F` says which points are feasible (`φ` may be anything
elsewhere: no statement uses it there). The box of the text is the set of feasible points; the theorems need the
remainder to be defined on finitely many of them, which holds for every finite box.
-/

open Function

namespace InteractionIndex

variable {K : Type*} [Fintype K] [DecidableEq K] {V : K → Type*}
variable {φ : (∀ k, V k) → ℝ} {F : (∀ k, V k) → Prop} {x₀ c d j x y : ∀ k, V k}

/-- Main effect: what setting knob `k` alone to `v` does to the objective. -/
def effect (φ : (∀ k, V k) → ℝ) (x₀ : ∀ k, V k) (k : K) (v : V k) : ℝ :=
  φ (update x₀ k v) - φ x₀

/-- Remainder: what the main effects leave of the change from the anchor `x₀` to `x`. -/
def remainder (φ : (∀ k, V k) → ℝ) (x₀ x : ∀ k, V k) : ℝ :=
  φ x - φ x₀ - ∑ k, effect φ x₀ k (x k)

/-- The remainder is defined at `x`: the point, the anchor and every axis point of `x` are feasible. -/
structure Defined (F : (∀ k, V k) → Prop) (x₀ x : ∀ k, V k) : Prop where
  point : F x
  anchor : F x₀
  axis : ∀ k, F (update x₀ k (x k))

/-- The interaction index: the largest minus the smallest remainder over the points where it is defined. -/
noncomputable def index (φ : (∀ k, V k) → ℝ) (F : (∀ k, V k) → Prop) (x₀ : ∀ k, V k) : ℝ :=
  sSup (remainder φ x₀ '' {x | Defined F x₀ x}) - sInf (remainder φ x₀ '' {x | Defined F x₀ x})

/-- A per-knob choice from `x₀`: every knob takes a value that is feasible and best if that knob alone moves. -/
def IsPerKnob (φ : (∀ k, V k) → ℝ) (F : (∀ k, V k) → Prop) (x₀ d : ∀ k, V k) : Prop :=
  ∀ k, F (update x₀ k (d k)) ∧ ∀ v, F (update x₀ k v) → φ (update x₀ k (d k)) ≤ φ (update x₀ k v)

/-- A joint choice: a feasible point with the lowest objective. -/
def IsJoint (φ : (∀ k, V k) → ℝ) (F : (∀ k, V k) → Prop) (j : ∀ k, V k) : Prop :=
  F j ∧ ∀ x, F x → φ j ≤ φ x

/-- A coordinate-wise minimum: a feasible point that no change of a single knob improves. -/
def IsCoordMin (φ : (∀ k, V k) → ℝ) (F : (∀ k, V k) → Prop) (c : ∀ k, V k) : Prop :=
  F c ∧ ∀ k v, F (update c k v) → φ c ≤ φ (update c k v)

omit [Fintype K] in
theorem defined_self (h : F x₀) : Defined F x₀ x₀ :=
  ⟨h, h, fun k => by simpa using h⟩

@[simp] theorem remainder_self (φ : (∀ k, V k) → ℝ) (x₀ : ∀ k, V k) : remainder φ x₀ x₀ = 0 := by
  simp [remainder, effect]

/-- The remainder vanishes on every axis through the anchor. -/
theorem remainder_axis (φ : (∀ k, V k) → ℝ) (x₀ : ∀ k, V k) (k : K) (v : V k) :
    remainder φ x₀ (update x₀ k v) = 0 := by
  have h : ∑ i, effect φ x₀ i (update x₀ k v i) = effect φ x₀ k v := by
    rw [Finset.sum_eq_single k]
    · simp
    · intro i _ hi
      simp [effect, update_of_ne hi]
    · simp
  rw [remainder, h, effect]
  ring

/-- Two knobs: changing one leaves the other. -/
theorem update_zero_one {β : Type*} (x : Fin 2 → β) (v : β) : update x 0 v 1 = x 1 := by simp

theorem update_one_zero {β : Type*} (x : Fin 2 → β) (v : β) : update x 1 v 0 = x 0 := by simp

theorem remainder_sub_le_index (hfin : {x | Defined F x₀ x}.Finite) (hx : Defined F x₀ x) (hy : Defined F x₀ y) :
    remainder φ x₀ x - remainder φ x₀ y ≤ index φ F x₀ :=
  sub_le_sub (le_csSup (hfin.image _).bddAbove ⟨x, hx, rfl⟩) (csInf_le (hfin.image _).bddBelow ⟨y, hy, rfl⟩)

theorem index_nonneg (hfin : {x | Defined F x₀ x}.Finite) (h : F x₀) : 0 ≤ index φ F x₀ := by
  simpa using remainder_sub_le_index (φ := φ) hfin (defined_self h) (defined_self h)

/-- **Theorem 1 (per-knob search).** What the per-knob choice loses against the joint choice is at most the
difference of their remainders, which is at most the index. -/
theorem per_knob_loss (hfin : {x | Defined F x₀ x}.Finite) (hd : IsPerKnob φ F x₀ d) (hj : IsJoint φ F j)
    (hD : Defined F x₀ d) (hJ : Defined F x₀ j) :
    0 ≤ φ d - φ j ∧ φ d - φ j ≤ remainder φ x₀ d - remainder φ x₀ j ∧
      remainder φ x₀ d - remainder φ x₀ j ≤ index φ F x₀ := by
  refine ⟨sub_nonneg.2 (hj.2 d hD.point), ?_, remainder_sub_le_index hfin hD hJ⟩
  have h : ∑ k, effect φ x₀ k (d k) ≤ ∑ k, effect φ x₀ k (j k) :=
    Finset.sum_le_sum fun k _ => sub_le_sub_right ((hd k).2 (j k) (hJ.axis k)) _
  unfold remainder
  linarith

/-- **Theorem 2 (iterated one-knob search).** A coordinate-wise minimum loses at most minus the remainder of the
joint choice anchored at it, which is at most the index there. -/
theorem one_knob_loss (hfin : {x | Defined F c x}.Finite) (hc : IsCoordMin φ F c) (hj : IsJoint φ F j)
    (hJ : Defined F c j) :
    0 ≤ φ c - φ j ∧ φ c - φ j ≤ -remainder φ c j ∧ -remainder φ c j ≤ index φ F c := by
  refine ⟨sub_nonneg.2 (hj.2 c hc.1), ?_, ?_⟩
  · have h : 0 ≤ ∑ k, effect φ c k (j k) :=
      Finset.sum_nonneg fun k _ => sub_nonneg.2 (hc.2 k (j k) (hJ.axis k))
    unfold remainder
    linarith
  · simpa using remainder_sub_le_index (φ := φ) hfin (defined_self hc.1) hJ

omit [Fintype K] in
/-- A joint choice is a coordinate-wise minimum. -/
theorem IsJoint.isCoordMin (hj : IsJoint φ F j) : IsCoordMin φ F j :=
  ⟨hj.1, fun _ _ h => hj.2 _ h⟩

/-- On a finite box with a feasible anchor both choices of Theorem 1 exist. -/
theorem exists_choices [∀ k, Finite (V k)] (φ : (∀ k, V k) → ℝ) (h : F x₀) :
    (∃ d, IsPerKnob φ F x₀ d) ∧ ∃ j, IsJoint φ F j := by
  constructor
  · have best : ∀ k, ∃ v, F (update x₀ k v) ∧ ∀ w, F (update x₀ k w) → φ (update x₀ k v) ≤ φ (update x₀ k w) := by
      intro k
      obtain ⟨v, hv, hmin⟩ := Set.exists_min_image {v | F (update x₀ k v)} (fun v => φ (update x₀ k v))
        (Set.toFinite _) ⟨x₀ k, by simpa using h⟩
      exact ⟨v, hv, hmin⟩
    choose d hd using best
    exact ⟨d, hd⟩
  · obtain ⟨j, hj, hmin⟩ := Set.exists_min_image {x | F x} φ (Set.toFinite _) ⟨x₀, h⟩
    exact ⟨j, hj, hmin⟩

/-- **Scaling (two knobs).** If the remainder grows no faster than `M` times the product of the two knobs' moves,
and those moves are at most `δ₁` and `δ₂`, the index is at most `2 M δ₁ δ₂`. -/
theorem index_le_of_product {V : Fin 2 → Type*} {φ : (∀ k, V k) → ℝ} {F : (∀ k, V k) → Prop} {x₀ : ∀ k, V k}
    (move : ∀ k, V k → ℝ) {M δ₁ δ₂ : ℝ} (hM : 0 ≤ M) (h₀ : F x₀)
    (hmove : ∀ x, Defined F x₀ x → 0 ≤ move 0 (x 0) ∧ move 0 (x 0) ≤ δ₁ ∧ 0 ≤ move 1 (x 1) ∧ move 1 (x 1) ≤ δ₂)
    (hR : ∀ x, Defined F x₀ x → |remainder φ x₀ x| ≤ M * move 0 (x 0) * move 1 (x 1)) :
    index φ F x₀ ≤ 2 * M * δ₁ * δ₂ := by
  have bound : ∀ x, Defined F x₀ x → |remainder φ x₀ x| ≤ M * δ₁ * δ₂ := by
    intro x hx
    obtain ⟨h1, h2, h3, h4⟩ := hmove x hx
    refine (hR x hx).trans ?_
    have hMm : M * move 0 (x 0) ≤ M * δ₁ := mul_le_mul_of_nonneg_left h2 hM
    exact mul_le_mul hMm h4 h3 (mul_nonneg hM (h1.trans h2))
  have hne : (remainder φ x₀ '' {x | Defined F x₀ x}).Nonempty := ⟨_, x₀, defined_self h₀, rfl⟩
  have hsup : sSup (remainder φ x₀ '' {x | Defined F x₀ x}) ≤ M * δ₁ * δ₂ :=
    csSup_le hne (by rintro _ ⟨x, hx, rfl⟩; exact (abs_le.1 (bound x hx)).2)
  have hinf : -(M * δ₁ * δ₂) ≤ sInf (remainder φ x₀ '' {x | Defined F x₀ x}) :=
    le_csInf hne (by rintro _ ⟨x, hx, rfl⟩; exact (abs_le.1 (bound x hx)).1)
  unfold index
  linarith

end InteractionIndex
