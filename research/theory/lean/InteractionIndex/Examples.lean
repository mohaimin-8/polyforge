import InteractionIndex.Basic
import Mathlib.Algebra.BigOperators.Fin
import Mathlib.Tactic.FinCases
import Mathlib.Tactic.NormNum
import Mathlib.Tactic.Ring

/-!
# The bounds are tight and their hypotheses are needed

`../INDEX_THEORY.md`, Proposition T3 and the facts under "Property checks". Two knobs with the values `false` (0)
and `true` (1); the anchor sets both to `false`.
-/

open Function

namespace InteractionIndex

/-- Two knobs with two values each. -/
abbrev Two := Fin 2 → Bool

/-- An objective on `Two` by its four values, the anchor's being 0. -/
def table (a b ab : ℝ) (x : Two) : ℝ :=
  if x 0 then (if x 1 then ab else a) else (if x 1 then b else 0)

def origin : Two := fun _ => false

def always : Two → Prop := fun _ => True

@[simp] theorem table_origin (a b ab : ℝ) : table a b ab origin = 0 := by
  simp [table, origin]

@[simp] theorem table_first (a b ab : ℝ) (v : Bool) : table a b ab (update origin 0 v) = if v then a else 0 := by
  simp [table, origin]

@[simp] theorem table_second (a b ab : ℝ) (v : Bool) : table a b ab (update origin 1 v) = if v then b else 0 := by
  simp [table, origin]

theorem defined_always (x₀ x : Two) : Defined always x₀ x := ⟨trivial, trivial, fun _ => trivial⟩

theorem remainder_table (a b ab : ℝ) (x : Two) :
    remainder (table a b ab) origin x = if x 0 ∧ x 1 then ab - a - b else 0 := by
  have h : remainder (table a b ab) origin x =
      table a b ab x - ((if x 0 then a else 0) + if x 1 then b else 0) := by
    simp [remainder, effect, Fin.sum_univ_two]
  rw [h, table]
  cases x 0 <;> cases x 1 <;> simp
  ring

theorem table_both (a b ab : ℝ) : table a b ab (fun _ => true) = ab := by
  simp [table]

/-- With every point feasible the index at the origin is the size of the one mixed difference. -/
theorem index_table {a b ab : ℝ} (h : 0 ≤ ab - a - b) : index (table a b ab) always origin = ab - a - b := by
  have hmax : IsGreatest (remainder (table a b ab) origin '' {x | Defined always origin x}) (ab - a - b) := by
    refine ⟨⟨fun _ => true, defined_always _ _, by simp [remainder_table]⟩, ?_⟩
    rintro _ ⟨x, -, rfl⟩
    rw [remainder_table]
    split_ifs
    · exact le_rfl
    · exact h
  have hmin : IsLeast (remainder (table a b ab) origin '' {x | Defined always origin x}) 0 := by
    refine ⟨⟨origin, defined_always _ _, remainder_self _ _⟩, ?_⟩
    rintro _ ⟨x, -, rfl⟩
    rw [remainder_table]
    split_ifs
    · exact h
    · exact le_rfl
  rw [index, hmax.csSup_eq, hmin.csInf_eq, sub_zero]

/-- **Proposition T3 (the bound is tight).** For every `ρ > 0` and `0 < η < ρ` there is an instance with index `ρ`
in which per-knob search loses `ρ - η`. -/
theorem bound_is_tight {ρ η : ℝ} (hη : 0 < η) (hρ : η < ρ) :
    ∃ (φ : Two → ℝ) (d j : Two), IsPerKnob φ always origin d ∧ IsJoint φ always j ∧
      index φ always origin = ρ ∧ φ d - φ j = ρ - η := by
  refine ⟨table (-η) (-η) (ρ - 2 * η), fun _ => true, update origin 0 true, ?_, ⟨trivial, ?_⟩, ?_, ?_⟩
  · intro k
    refine ⟨trivial, fun v _ => ?_⟩
    fin_cases k <;> cases v <;> simp [hη.le]
  · intro x _
    rw [table_first, ite_eq_left rfl, table]
    split_ifs <;> linarith
  · have h : 0 ≤ ρ - 2 * η - -η - -η := by linarith
    rw [index_table h]
    ring
  · rw [table_both, table_first, ite_eq_left rfl]
    ring

/-- With ties broken towards the move, Theorem 1 holds with equality: the loss is the whole index. -/
theorem per_knob_loss_attained {ρ : ℝ} (hρ : 0 ≤ ρ) :
    ∃ (φ : Two → ℝ) (d j : Two), IsPerKnob φ always origin d ∧ IsJoint φ always j ∧
      index φ always origin = ρ ∧ φ d - φ j = ρ := by
  refine ⟨table 0 0 ρ, fun _ => true, origin, ?_, ⟨trivial, ?_⟩, ?_, ?_⟩
  · intro k
    refine ⟨trivial, fun v _ => ?_⟩
    fin_cases k <;> cases v <;> simp
  · intro x _
    rw [table_origin, table]
    split_ifs <;> linarith
  · have h : 0 ≤ ρ - 0 - 0 := by linarith
    rw [index_table h]
    ring
  · rw [table_both, table_origin, sub_zero]

/-- Theorem 2 holds with equality too: a coordinate-wise minimum that loses minus the remainder of the optimum. -/
theorem one_knob_loss_attained {ρ : ℝ} (hρ : 0 ≤ ρ) :
    ∃ (φ : Two → ℝ) (j : Two), IsCoordMin φ always origin ∧ IsJoint φ always j ∧
      φ origin - φ j = ρ ∧ -remainder φ origin j = ρ := by
  refine ⟨table 0 0 (-ρ), fun _ => true, ⟨trivial, ?_⟩, ⟨trivial, ?_⟩, ?_, ?_⟩
  · intro k v _
    fin_cases k <;> cases v <;> simp
  · intro x _
    rw [table_both, table]
    split_ifs <;> linarith
  · rw [table_both, table_origin]
    ring
  · simp [remainder_table]

/-- Feasible points of the next example: all but the second knob's move alone. -/
def noSecondAlone : Two → Prop := fun x => ¬(x 0 = false ∧ x 1 = true)

/-- **The hypothesis on the joint choice cannot be dropped.** Where the remainder is not defined at the joint choice,
per-knob search can lose 4 while the index is 0. -/
theorem hypothesis_needed :
    ∃ (φ : Two → ℝ) (d j : Two), IsPerKnob φ noSecondAlone origin d ∧ IsJoint φ noSecondAlone j ∧
      Defined noSecondAlone origin d ∧ ¬Defined noSecondAlone origin j ∧
      index φ noSecondAlone origin = 0 ∧ φ d - φ j = 4 := by
  have hdef : ∀ x, Defined noSecondAlone origin x ↔ x 1 = false := by
    intro x
    constructor
    · intro h
      have := h.axis 1
      simpa [noSecondAlone, origin] using this
    · intro h
      refine ⟨by simp [noSecondAlone, h], by simp [noSecondAlone, origin], fun k => ?_⟩
      fin_cases k <;> simp [noSecondAlone, origin, h]
  refine ⟨table (-1) 0 (-5), update origin 0 true, fun _ => true, ?_, ⟨?_, ?_⟩, ?_, ?_, ?_, ?_⟩
  · intro k
    fin_cases k
    · refine ⟨by simp [noSecondAlone, origin], fun v _ => ?_⟩
      cases v <;> simp
    · refine ⟨by simp [noSecondAlone, origin], fun v hv => ?_⟩
      cases v
      · simp [table, origin]
      · simp [noSecondAlone, origin] at hv
  · simp [noSecondAlone]
  · intro x _
    rw [table_both, table]
    split_ifs <;> norm_num
  · rw [hdef]
    simp [origin]
  · rw [hdef]
    simp
  · have himage : remainder (table (-1) 0 (-5)) origin '' {x | Defined noSecondAlone origin x} = {0} := by
      ext r
      constructor
      · rintro ⟨x, hx, rfl⟩
        have h1 : x 1 = false := (hdef x).1 hx
        simp [remainder_table, h1]
      · rintro rfl
        exact ⟨origin, (hdef _).2 (by simp [origin]), remainder_self _ _⟩
    rw [index, himage, csSup_singleton, csInf_singleton, sub_self]
  · rw [table_both, table_first, ite_eq_left rfl]
    norm_num

end InteractionIndex
