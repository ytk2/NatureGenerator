# Sprint 41 Plan — TPMS Samples per Cell Resolution

## Status

Implemented. Automated validation and real Autodesk Fusion acceptance on macOS
are complete. Changes remain uncommitted and unpushed.

Real Fusion confirmed Samples per Cell Preview and Apply, policy switching,
retained policy-specific values, full-resolution Apply regeneration, and
pre-allocation rejection of an oversized derived Preview. Cell Count edits
that remain visually changed without updating Calculated dimensions are the
separately recorded Sprint 40 command-session bank synchronization limitation;
they are not treated as a Sprint 41 resolution-policy failure.

## Goal

Let TPMS resolution follow the resolved number of physical cells while keeping
the released explicit Resolution X/Y/Z workflow unchanged by default.

This returns development to the Fusion-independent TPMS sampling pipeline after
the host-specific UI work in Sprint 40. It does not attempt to solve the
deferred Fusion group-expansion or Domain-control replacement behaviors.

## Proposed user model

Add one resolution-policy choice:

- **Explicit Resolution** — existing Resolution X/Y/Z behavior and default
- **Samples per Cell** — one integer density applied to each resolved axis

For Samples per Cell, the requested full-resolution sample shape is derived
from the resolved physical cell counts. Fractional effective cell counts in
Dimensions mode remain meaningful; the derived interval count must cover the
entire resolved domain and then be converted to the sample-point convention
used by the existing volume pipeline.

Preview Quality continues to select Draft, Standard, or Final only after the
full requested resolution has been resolved. Apply always uses the full
derived resolution.

## Scope

- add immutable resolution-policy metadata and request fields
- centralize conversion from resolved domain and Samples per Cell to requested
  X/Y/Z resolution
- define rounding and sample-point semantics explicitly
- reuse existing Preview Quality scaling after policy resolution
- run all existing scalar-sample, memory, and cap-complexity safety checks on
  the effective derived shape before allocation
- report requested policy, Samples per Cell, and derived resolution in cost
  estimates and Fusion diagnostics
- add Fusion-independent equivalence and boundary tests
- preserve all canonical TPMS digests under Explicit Resolution
- expose the policy through the TPMS command without expanding Sprint 40's
  active-bank replacement responsibilities

## Exclusions

- changes to TPMS scalar fields, normalization, gradients, or extraction
- adaptive octrees, GPU sampling, background work, or cancellation
- Selected Body clipping
- BRep conversion, remeshing, decimation, or print analysis
- fixes for Preview loss on group expansion
- redesign of Dimensions / Cell Count native control replacement

## Fixed decisions

- Resolution Policy is an enum with stable values `explicit` and
  `samples_per_cell`; `explicit` is the default for backward compatibility.
- Samples per Cell is an integer from 4 through 64 with a default of 12. Its
  inactive value never affects Explicit Resolution output or Preview identity.
- Existing volume resolution values count sample points, not grid intervals.
- For each axis, Samples per Cell derives the full-resolution sample count as
  `max(8, ceil(effective_cells * samples_per_cell) + 1)`. The ceiling guarantees
  that fractional Dimensions-mode cells cover the complete physical domain;
  the additional endpoint converts intervals to sample points.
- Draft, Standard, and Final reuse the existing sample-count scaling and
  minimum-effective-resolution behavior after full resolution is derived.
- Derived resolution is not silently clamped to the explicit input maximum.
  Existing centralized sample, memory, topology, and cap-complexity policies
  must reject unsafe requests before allocation with actionable diagnostics.
- Explicit Resolution controls and Samples per Cell use conditional visibility
  in the existing Quality group. Sprint 41 must not modify the Domain bank
  replacement mechanism or attempt the deferred Sprint 40 host fixes.

## Definition of done

- Explicit Resolution remains the default and preserves released outputs
- equivalent resolved domains derive equivalent resolutions across Domain Modes
- fractional Dimensions-mode cell counts cover the complete domain
- Draft, Standard, and Final operate on the derived full resolution
- Apply uses the full derived resolution and never reuses Preview geometry
- unsafe derived shapes fail before scalar-grid allocation
- focused and complete warnings-as-errors suites pass
- real Fusion shows the policy and produces Preview and permanent MeshBodies
- changes remain uncommitted and unpushed until review and Fusion acceptance
