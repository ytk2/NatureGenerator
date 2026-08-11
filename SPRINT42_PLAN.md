# Sprint 42 Plan: TPMS Fusion UI Stabilization

## Goal

Stabilize the native Fusion TPMS Volume command without changing TPMS
geometry, resolution mathematics, or Preview/Apply ownership.

## Deliverables

- synchronize the displayed active Domain bank at edits and request boundaries
- avoid rereading an active bank immediately after its authoritative edit event
- retain independent Dimensions and Cell Count banks in Python session state
- restore invalidated Preview bodies after native group expansion without
  regenerating TPMS geometry
- extend focused tests and opt-in `TPMS_UI_TRACE` evidence
- preserve Sprint 38–41 geometry and lifecycle regressions

## Exclusions

No TPMS mathematics, extraction, capping, wall-thickness, resolution-policy,
threading, background generation, remeshing, BRep, or operator-stack changes
are included.

## Status

Implementation, automated validation, and real Autodesk Fusion manual
acceptance are complete. Acceptance passed on macOS on 2026-08-11 with the
`TPMS_UI_TRACE` output archived in
`docs/evidence/sprint42_tpms_ui_trace.txt`.
