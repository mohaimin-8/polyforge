import InteractionIndex.Basic
import InteractionIndex.Drift
import InteractionIndex.Examples
import InteractionIndex.Game
import InteractionIndex.Run
import InteractionIndex.Sampling
import Lean

/-!
# What the proofs rest on

Building this file fails when a declaration of the project rests on anything but Lean's three standard axioms:
propositional extensionality, choice and the soundness of quotients. A proof left out (`sorry`) counts as an axiom, so
it fails too.
-/

open Lean Elab Command

namespace InteractionIndex

/-- The statements `../INDEX_THEORY.md` makes; the table in `README.md` says which is which. -/
def statements : Array Name := #[
  ``per_knob_loss, ``one_knob_loss, ``exists_choices, ``index_le_of_product, ``bound_is_tight,
  ``per_knob_loss_attained, ``one_knob_loss_attained, ``hypothesis_needed, ``per_knob_run, ``per_knob_run_sum,
  ``Drift.excess_and_index, ``Drift.no_bound_by_summed_index, ``sampled_range, ``fifty_nine_draws,
  ``shared_isExactPotential, ``isNash_iff_isCoordMin, ``improvement_stops, ``stopped_isCoordMin, ``equilibrium_loss,
  ``isExactPotential_iff_aligned, ``aligned_isNash_iff, ``chase_has_no_equilibrium, ``thrift_equilibrium,
  ``misaligned_at_index_zero]

run_cmd do
  let env ← getEnv
  let allowed := #[``propext, ``Classical.choice, ``Quot.sound]
  let own := env.constants.map₁.toList.filterMap fun (name, _) => do
    let idx ← env.getModuleIdxFor? name
    if (`InteractionIndex).isPrefixOf env.header.moduleNames[idx.toNat]! then some name else none
  for name in statements do
    unless own.contains name do throwError "{name} is not a declaration of the project"
  for name in own do
    for used in ← liftCoreM (collectAxioms name) do
      unless allowed.contains used do throwError "{name} rests on {used}"
  logInfo m!"{statements.size} statements and {own.length} declarations in all rest on the standard axioms alone"

end InteractionIndex
