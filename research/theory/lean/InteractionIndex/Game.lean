import InteractionIndex.Basic
import Mathlib.Algebra.BigOperators.Fin
import Mathlib.Order.Monotone.Basic
import Mathlib.Tactic.NormNum

/-!
# The knobs as players of a game

`../INDEX_THEORY.md`, Proposition T6. Player `k` chooses knob `k` and pays `ψ k`. Every point is feasible here.
-/

open Function

namespace InteractionIndex

variable {K : Type*} [DecidableEq K] {V : K → Type*}
variable {φ : (∀ k, V k) → ℝ} {ψ : K → (∀ k, V k) → ℝ} {x : ∀ k, V k}

/-- A pure Nash equilibrium: no player lowers its own cost by changing its knob alone. -/
def IsNash (ψ : K → (∀ k, V k) → ℝ) (x : ∀ k, V k) : Prop :=
  ∀ k v, ψ k x ≤ ψ k (update x k v)

/-- An exact potential (Monderer and Shapley 1996): a player's move changes its cost and `φ` by the same amount. -/
def IsExactPotential (φ : (∀ k, V k) → ℝ) (ψ : K → (∀ k, V k) → ℝ) : Prop :=
  ∀ k x v, ψ k (update x k v) - ψ k x = φ (update x k v) - φ x

/-- T6, 1: where every player pays the shared objective, that objective is an exact potential. -/
theorem shared_isExactPotential : IsExactPotential φ (fun _ : K => φ) :=
  fun _ _ _ => rfl

/-- T6, 2: the equilibria of the shared objective are its coordinate-wise minima. -/
theorem isNash_iff_isCoordMin : IsNash (fun _ : K => φ) x ↔ IsCoordMin φ (fun _ => True) x :=
  ⟨fun h => ⟨trivial, fun k v _ => h k v⟩, fun h k v => h.2 k v trivial⟩

/-- T6, 3: on a finite box no sequence of strictly improving moves goes on for ever, so iterated one-knob search
stops; and it stops only where no single-knob move improves, which is a coordinate-wise minimum. -/
theorem improvement_stops [Finite (∀ k, V k)] (s : ℕ → ∀ k, V k) : ∃ n, ¬φ (s (n + 1)) < φ (s n) := by
  by_contra! h
  have hanti : StrictAnti fun n => φ (s n) := strictAnti_nat_of_succ_lt h
  exact not_injective_infinite_finite s (Injective.of_comp (f := φ) hanti.injective)

theorem stopped_isCoordMin (h : ∀ k v, ¬φ (update x k v) < φ x) : IsCoordMin φ (fun _ => True) x :=
  ⟨trivial, fun k v _ => not_lt.1 (h k v)⟩

/-- T6, 4: Theorem 2 bounds what any equilibrium of the shared objective loses. -/
theorem equilibrium_loss [Fintype K] [∀ k, Finite (V k)] {j : ∀ k, V k} (hx : IsNash (fun _ : K => φ) x)
    (hj : IsJoint φ (fun _ => True) j) :
    0 ≤ φ x - φ j ∧ φ x - φ j ≤ -remainder φ x j ∧ -remainder φ x j ≤ index φ (fun _ => True) x :=
  one_knob_loss (Set.toFinite _) (isNash_iff_isCoordMin.1 hx) hj ⟨trivial, trivial, fun _ => trivial⟩

/-- Aligned objectives: `φ` is an exact potential if and only if every player pays `φ` plus something that its own
knob does not change. -/
theorem isExactPotential_iff_aligned :
    IsExactPotential φ ψ ↔ ∀ k x v, ψ k (update x k v) - φ (update x k v) = ψ k x - φ x := by
  constructor <;> intro h k x v <;> linarith [h k x v]

theorem aligned_isNash_iff (h : IsExactPotential φ ψ) : IsNash ψ x ↔ IsNash (fun _ : K => φ) x := by
  constructor <;> intro hx k v <;> linarith [h k x v, hx k v]

/-! ### Controllers with objectives of their own -/

/-- The first controller follows the second; the second leans against the first. -/
def chase (k : Fin 2) (x : Fin 2 → Bool) : ℝ :=
  if k = 0 then (if x 0 = x 1 then 0 else 1) else (if x 0 = x 1 then 1 else 0)

/-- Counterexample 1: such controllers need not have any equilibrium. -/
theorem chase_has_no_equilibrium : ¬∃ x, IsNash chase x := by
  rintro ⟨x, h⟩
  have h0 := h 0 (x 1)
  have h1 := h 1 (!x 0)
  by_cases hx : x 0 = x 1
  · simp [chase, hx] at h1
    linarith
  · simp [chase, hx] at h0
    linarith

/-- Counterexample 2: each controller minimises its own resource. The shared objective is additive, so its
remainder is zero everywhere, and yet the only equilibrium loses 2. -/
def value (x : Fin 2 → Bool) : ℝ := -((if x 0 then 1 else 0) + if x 1 then 1 else 0)

def thrift (k : Fin 2) (x : Fin 2 → Bool) : ℝ := if x k then 1 else 0

theorem thrift_equilibrium {x : Fin 2 → Bool} (h : IsNash thrift x) : x = fun _ => false := by
  funext k
  have hk := h k false
  cases hx : x k
  · rfl
  · simp [thrift, hx] at hk
    linarith

theorem misaligned_at_index_zero :
    (∀ x₀ x, remainder value x₀ x = 0) ∧ IsNash thrift (fun _ => false) ∧
      value (fun _ => false) - value (fun _ => true) = 2 := by
  refine ⟨fun x₀ x => ?_, fun k v => ?_, ?_⟩
  · simp only [remainder, effect, value, Fin.sum_univ_two, update_self, ne_eq, one_ne_zero, not_false_eq_true,
      update_of_ne, zero_ne_one]
    ring
  · simp only [thrift]
    split_ifs <;> norm_num
  · norm_num [value]

end InteractionIndex
