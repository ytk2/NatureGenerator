# Sprint 43 Design: Smooth / Relax Operator

## Architecture

`SmoothRelaxOperator` implements the existing Fusion-independent
`ProceduralOperator` contract. The registry supplies all UI metadata, and the
existing `OperatorPipeline` passes the actual immutable output mesh from one
stage to the next. No operator knows its slot or adjacent operators.

## Algorithm

For vertex position `p` with the arithmetic mean `a` of its unique neighbors:

```text
L(p) = a - p
p' = p + c L(p)
```

Each iteration performs two Jacobi passes:

```text
lambda =  0.50 * Strength
mu     = -0.53 * Strength
positions = Jacobi(positions, lambda)
positions = Jacobi(positions, mu)
```

The positive pass smooths local variation. The slightly stronger negative pass
partially compensates shrinkage. Scaling both coefficients keeps Strength
monotonic while avoiding abrupt full-neighbor replacement. This is shrinkage
suppression, not volume preservation.

Every pass reads one immutable vertex snapshot and writes a new tuple. Stable
vertex-index order and sorted unique adjacency eliminate face, set, and mapping
iteration-order effects. `math.fsum` provides deterministic neighbor sums.

## Adjacency and boundary policy

Adjacency comes from all face edges. Sets remove duplicate neighbor
contributions, then each neighbor list is sorted. Undirected edge incidence is
counted independently. With Preserve Boundary enabled, both vertices of every
edge whose incidence is not exactly two are fixed in both passes. This covers
open boundaries and obvious non-manifold edges. With it disabled, those
vertices may move. Isolated vertices have no Laplacian and never move.

## Parameters

| ID | Label | Type | Default | Range |
| --- | --- | --- | ---: | ---: |
| `strength` | Strength | float | 0.5 | 0.0–1.0 |
| `iterations` | Iterations | integer | 5 | 1–50 |
| `preserve_boundary` | Preserve Boundary | boolean | true | — |

Strength zero is an exact identity, including vertices, faces, and digest.

## Topology and determinism contract

Only vertex positions change. Vertex/face counts, face indices and ordering,
winding, connected-component and edge topology, units, provenance, and source
immutability remain. Bounds, area, signed volume, and digest may change. Every
moved coordinate is finite-checked. Self-intersection and exact volume
preservation are not claimed.

## Safety policy

```text
predicted_work = iterations * (vertex_count + face_count) * 2
```

The multiplier represents two passes. Central limits are 10,000,000 Preview
and 25,000,000 Final work units. Typical medium meshes remain below Preview
capacity, while dense post-Subdivision stages are rejected before adjacency or
vertex-array allocation. Equality is accepted; no clamp or iteration reduction
occurs. Errors report context, mesh counts, iterations, prediction, limit, and
corrective action.

A local dependency-free reference run on a 10,000-vertex, 19,602-face grid at
five iterations (296,020 predicted work units) completed in approximately
0.260 seconds. The limits deliberately leave substantial headroom above this
typical case while bounding synchronous Fusion work.

## Operator Stack and generic UI

The registry exposes all three parameters to all three slots. Existing hidden
controls preserve independent per-slot values. Request identity contains source
digest, ordered operator IDs, every sorted parameter pair, and context. An
identical valid Preview keeps its existing owned body without rerunning core.

Covered chains include Subdivision, Noise, Voronoi Surface, Gyroid Surface,
Pass Through, and repeated Smooth / Relax in relevant orders.

## Preview and Apply ownership

Existing selection, Preview replacement, Apply, Cancel, destroy, and add-in
stop lifecycle remains in control. Preview and Final validate the actual mesh
entering the stage. Final never reuses Preview geometry. Failure leaves no
partial owned body and never modifies the selected source.

### Stable source selection state

Real Fusion can temporarily report a zero-count `SelectionCommandInput` while
processing an unrelated parameter or operator event. Procedural Lab therefore
captures the selected Fusion entity only on an explicit Input Geometry event
and retains that valid entity reference as command-owned source state.
Parameter changes, operator changes, Preview cleanup, and temporary-body
replacement neither reread nor clear it. If Fusion drops only the visual
selection presentation, the same stored valid entity is re-added; no different
body is substituted.

Preview and Final tessellate the same retained entity independently, preserving
their different tessellation tolerances rather than freezing an early
`TriangleMesh`. Validate checks the retained entity. Explicit empty Input
Geometry events clear state, invalid/deleted entities fail `isValid`, and
command destroy clears the reference. Preview ownership remains confined to
`ProceduralPreviewController` and cannot delete the source entity.

## Limitations

- uniform weights do not preserve sharp creases
- large parameters can change volume or create intersections
- no remeshing or triangle-quality improvement
- no UV, material, texture, or separate normal-channel transfer
- synchronous MeshBody output only

## Manual Fusion acceptance checklist

- [x] Select a low- or medium-density MeshBody or BRepBody.
- [x] Operator 1: Subdivision Level 1.
- [x] Operator 2: Smooth / Relax, Strength 0.5, Iterations 5, Preserve Boundary enabled.
- [x] Preview one temporary MeshBody and confirm the source is unchanged.
- [x] Change parameters and confirm replacement of the old Preview.
- [x] Compare Preserve Boundary enabled/disabled on an open mesh.
- [x] Reverse operator order and confirm a different result.
- [x] Repeat an identical Preview and confirm no core regeneration.
- [x] Reject oversized work without a partial body.
- [x] Apply one permanent body; confirm Cancel/stop remove only temporary bodies.
- [x] Smoke-test Generate Nature, Nature Library, and TPMS Volume.

Real Fusion acceptance passed on macOS (2026-08-11): a Solid Body source with
the Subdivision → Smooth / Relax stack produced one temporary Preview MeshBody
with the source unchanged, parameter edits replaced the previous Preview,
Preserve Boundary on/off produced visibly different boundary behavior,
reversing the operator order produced a different result, and Apply created
one permanent MeshBody (510 vertices, 656 faces) with deterministic digests
recorded in the Text Commands log.
