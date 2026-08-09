# Sprint 41 Design — TPMS Samples per Cell Resolution

## Summary

TPMS Volume supports two Fusion-independent full-resolution policies:

- `explicit` preserves Resolution X/Y/Z and remains the default.
- `samples_per_cell` derives each axis from the resolved physical cell count.

The policy changes only resolution selection. TPMS fields, normalization,
gradients, extraction, closure, mesh ordering, and canonical Explicit digests
are unchanged.

## Sample points and intervals

Existing resolution values count sample points, including both domain
endpoints. A resolution of 13 therefore contains 12 grid intervals. Samples
per Cell first derives the required interval count and then adds the endpoint:

```text
intervals(axis) = ceil(effective_cells(axis) * samples_per_cell)
full_resolution(axis) = max(8, intervals(axis) + 1)
```

Examples at 12 Samples per Cell:

- 3 cells: `ceil(3 * 12) + 1 = 37` sample points
- 1 cell: `ceil(1 * 12) + 1 = 13` sample points
- 3.25 cells: `ceil(3.25 * 12) + 1 = 40` sample points

Fractional Dimensions-mode cells are rounded upward so sampling covers the
complete physical domain. Cell Count and Dimensions requests with the same
resolved domain and Period derive the same resolution.

## Resolution and Preview order

Resolution selection is centralized in `volume/resolution_policy.py`:

```text
resolve_domain(request)
  -> choose full resolution from Resolution Policy
  -> apply Preview Quality scale to sample-point counts
  -> apply MINIMUM_EFFECTIVE_RESOLUTION
  -> estimate cost and validate safety
  -> allocate scalar grids
```

Draft, Standard, and Final retain scales 0.50, 0.75, and 1.00 with the released
rounding rule. Apply always uses scale 1.00 and regenerates the full derived
grid; it never reuses Preview geometry.

## Cost and safety validation

`VolumeResolutionSelection` and `VolumeCostEstimate` record:

- active Resolution Policy
- Samples per Cell only when active
- full/final resolution
- effective Preview or Apply resolution
- applied Preview scale
- sample spacing and intervals per cell
- scalar samples, known grid memory, cells, and cap estimate

The effective derived resolution enters the existing scalar-sample, memory,
wall-thickness, cap-complexity, and topology pre-allocation checks. Derived
axes are not clamped to the Explicit control maximum of 160. Unsafe requests
fail before `VoxelGrid` allocation with policy, density, derived resolution,
required samples, and active limit in the diagnostic.

## Backward compatibility

`ResolutionPolicy.EXPLICIT` and Samples per Cell 12 are defaults. Existing
request constructors therefore keep `request.resolution` and all released
geometry unchanged. Samples per Cell is inactive in Explicit mode; Resolution
X/Y/Z are inactive in Samples per Cell mode. Inactive values are omitted from
effective Preview identity because identity compares effective resolution, not
the policy label.

## Fusion UI

Quality contains:

```text
Preview Quality
Resolution Policy
  Explicit Resolution -> Resolution X / Y / Z
  Samples per Cell     -> Samples per Cell
```

Both control banks remain instantiated so switching policy retains their
values. Both policy and density changes are ordinary geometry-affecting events
and use the existing synchronous Preview coordinator.

## Sprint 40 boundaries

This sprint intentionally does not change:

- temporary Preview behavior during Quality or Advanced expansion
- Dimensions/Cell Count native-control replacement UX
- `TPMS_UI_TRACE`
- the Domain bank architecture

No thread, async task, timer, sleep, polling, or `adsk.doEvents` workaround is
introduced.

## Manual Fusion acceptance checklist

- [ ] TPMS Volume opens with Resolution Policy set to Explicit Resolution
- [ ] Explicit shows Resolution X/Y/Z and hides Samples per Cell
- [ ] Existing Explicit Preview is unchanged
- [ ] Samples per Cell shows one density control and hides Resolution X/Y/Z
- [ ] Samples per Cell defaults to 12 and accepts 4 through 64
- [ ] switching policies preserves both control banks
- [ ] a 3 × 2 × 1 cell domain at density 12 resolves to 37 × 25 × 13
- [ ] fractional Dimensions-mode cells cover the complete domain
- [ ] Draft, Standard, and Final visibly change Preview density
- [ ] Apply regenerates the full derived resolution
- [ ] equivalent Dimensions and Cell Count domains produce equivalent output
- [ ] changing inactive Explicit values does not change derived output
- [ ] changing inactive Samples per Cell does not change Explicit output
- [ ] oversized derived Preview is rejected before generation
- [ ] the error reports policy, density, resolution, samples, and limit
- [ ] repeated Preview leaves one owned MeshBody
- [ ] manual Preview works with Auto Preview disabled
- [ ] OK creates one permanent MeshBody
- [ ] Cancel and add-in stop remove owned temporary bodies
- [ ] all four TPMS types remain operational
- [ ] Generate Nature and Procedural Lab remain operational

## Real Fusion acceptance — 2026-08-09

Real Autodesk Fusion testing on macOS confirmed the Sprint 41 resolution
pipeline:

- Cell Count 3 / 2 / 1 at Period 20 mm and Samples per Cell 12 produced full
  resolution 37 × 25 × 13.
- Standard Preview applied the existing 0.75 scale afterward, producing
  28 × 19 × 10 samples, 9 × 9 × 9 intervals per effective cell, and 5,320
  scalar samples.
- Apply regenerated 37 × 25 × 13 samples, reported 12 × 12 × 12 intervals per
  cell and 12,025 scalar samples, created a permanent MeshBody, and completed.
- switching between Explicit Resolution and Samples per Cell retained the
  policy-specific values.
- Dimensions 80 × 40 × 20 mm at Period 20 mm and Samples per Cell 64 derived
  final resolution 257 × 129 × 65 and Standard resolution 193 × 97 × 49. The
  request required 917,329 scalar samples and was rejected before allocation
  against the 750,000 Preview limit with an actionable diagnostic.

During the safety test, Cell Count controls could visually show edited values
while Calculated dimensions and the generated request retained the previous
bank values. This reproduces the deferred Sprint 40 native-control/Python-bank
synchronization limitation. The equivalent Dimensions request proved the
Sprint 41 resolution and safety behavior independently, so Sprint 41 is
accepted without broadening its scope to the host-specific Domain fix.
