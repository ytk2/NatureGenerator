# Sprint 43 Plan: Smooth / Relax Operator

## Goal

Add deterministic topology-preserving mesh relaxation to every Procedural Lab
Operator Stack slot without introducing Fusion dependencies into the operator.

## Deliverables

- uniform-weight two-pass Jacobi Laplacian kernel
- `SmoothRelaxOperator` and registry-driven parameters
- boundary, non-manifold, isolated-vertex, topology, and determinism contracts
- centralized Preview and Final work limits
- mixed stack, generic UI, identity, and lifecycle regression coverage
- stable command-owned source entity state across unrelated Fusion UI events
- Sprint 43 design and user documentation

## Exclusions

No remeshing, topology edits, crease detection, curvature flow, external
numerical dependency, background work, BRep conversion, TPMS Volume change, or
variable-length stack is included.

## Status

Implementation, automated validation, and real Autodesk Fusion manual
acceptance are complete. Acceptance passed on macOS on 2026-08-11.
