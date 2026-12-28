# The statements of `INDEX_THEORY.md`, checked by Lean 4

Every proof here is compiled by Lean 4 (v4.37.1) against Mathlib (v4.37.1, pinned with its dependencies in
`lake-manifest.json`). CI (`.github/workflows/lean.yml`) builds the project from nothing on every change to it and
then replays the finished proofs in Lean's kernel with `leanchecker`.

| `../INDEX_THEORY.md` | Lean name | file |
|---|---|---|
| Theorem 1, per-knob search | `per_knob_loss` | `InteractionIndex/Basic.lean` |
| Theorem 2, iterated one-knob search | `one_knob_loss` | |
| both choices of Theorem 1 exist on a finite box | `exists_choices` | |
| the index of two knobs scales with the product of their moves | `index_le_of_product` | |
| Proposition T3, the bound is tight | `bound_is_tight` | `InteractionIndex/Examples.lean` |
| with ties, Theorems 1 and 2 hold with equality | `per_knob_loss_attained`, `one_knob_loss_attained` | |
| the hypothesis on the joint choice cannot be dropped | `hypothesis_needed` | |
| Theorem T4', whole runs within reach | `per_knob_run`, `per_knob_run_sum` | `InteractionIndex/Run.lean` |
| the plan's conjecture on whole runs fails | `Drift.excess_and_index`, `Drift.no_bound_by_summed_index` | `InteractionIndex/Drift.lean` |
| Proposition T5, the index from random samples | `sampled_range`, `fifty_nine_draws` | `InteractionIndex/Sampling.lean` |
| Proposition T6, the knobs as players | `shared_isExactPotential`, `isNash_iff_isCoordMin`, `improvement_stops`, `stopped_isCoordMin`, `equilibrium_loss` | `InteractionIndex/Game.lean` |
| aligned objectives | `isExactPotential_iff_aligned`, `aligned_isNash_iff` | |
| misaligned objectives: no equilibrium, or a bad one at index 0 | `chase_has_no_equilibrium`, `thrift_equilibrium`, `misaligned_at_index_zero` | |

`InteractionIndex/Axioms.lean` makes the build fail if one of these names is missing, or if any declaration of the
project rests on more than Lean's three standard axioms. A proof left out (`sorry`) counts as such an axiom.

## How the Lean statements differ from the text

- The text speaks of a finite box. Theorems 1 and 2 are proved for any number of knobs and any sets of values, as long
  as the remainder is defined at finitely many points; every finite box is such a case.
- A probability in T5 is the share of the `m`-tuples of points, all equally likely, that have the property.
- The counterexample to the conjecture runs on the whole grid of the integers, so that one run serves every length.

Not here: T4a, the two-step draft (no paper uses it), and what `../PROPERTY_CHECKS.md` counts by computer.

## Build it

With [elan](https://github.com/leanprover/elan) installed, from this directory:

```bash
lake exe cache get   # Mathlib, compiled (several GB)
lake build
```
