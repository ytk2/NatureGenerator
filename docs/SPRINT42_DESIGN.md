# Sprint 42 Design: TPMS Fusion UI Stabilization

## Observed Fusion defects

Real Fusion exposed two host-integration gaps. A current Cell Count spinner
could display a committed value while the Python bank retained an older value,
so diagnostics and requests could still use `1 / 1 / 1`. Separately, expanding
or collapsing a native group could invalidate Fusion's temporary Preview
transaction while the display-only event supplied no restoration trigger.

## Domain-bank ownership and root cause

`TPMSParameterBankState` remains the long-term source of truth for both banks.
Only the three controls currently displayed for the active mode are user-input
sources. The old handler read all three controls from its semantic mapping for
every edit. Fusion can deliver a current generation-specific event object
before that mapping reflects the committed display value, allowing the event's
visible value and the stored bank to diverge. Earlier fakes used the same object
for the event and semantic mapping, so they could not reproduce this ordering.

The first Sprint 42 correction still called the general request-boundary
snapshot immediately after `handle_edit()`. In real Fusion, that second read can
temporarily return the old semantic-control value. It therefore overwrote the
new single-field event value before diagnostics and the pending Preview request
were built. The regression fixture now deliberately returns the new event value
on the event read and an old value on an immediate mapping read.

Current generation-specific IDs are resolved through `current_bank_ids`. The
resolved semantic mapping is rebound to the event's actual live control, and
only that semantic field is updated. Removed generation IDs remain stale and
are ignored. Inactive controls do not exist and are never reconstructed as a
hidden source of truth.

## Synchronization boundaries

Manual Preview, Apply, Validate, and automatic Preview-request construction
snapshot only the displayed active bank before reading a request. This defends
against a Fusion commit whose final displayed value arrives at a request
boundary without a matching edit callback. The exception is an active Domain
bank edit: `handle_edit()` has already accepted the authoritative event value,
so its immediate diagnostics and Preview request are built directly from state
without a second three-field snapshot. Non-bank parameter events retain the
defensive active-bank synchronization. Diagnostics then read Python state. The
Dimensions and Cell Count dictionaries remain independent.

Mode switching retains this order:

1. snapshot the outgoing active controls;
2. change the state-owned active mode;
3. enter the restoration guard;
4. delete the outgoing generation and create the destination generation;
5. restore and verify destination values;
6. leave the guard in `finally`;
7. construct at most one effective Preview request.

Nested restoration events cannot be interpreted as edits.

## Display-only Preview restoration

All four native group IDs classify as `DISPLAY_ONLY`. Their handler changes
only the restore trigger. It does not validate, create a request, change
identity or pending/current coordinator state, or execute the TPMS core. At the
next native `executePreview`, `restore_if_missing()` keeps a valid body as-is,
does nothing without a snapshot, or reinserts the cached immutable
`TriangleMesh` when Fusion invalidated the owned body. Auto Preview may be on or
off; restoration is distinct from regeneration and does not increment the core
generation counter.

## Diagnostics and tracing

Calculated dimensions are derived from the state-owned active Cell Count bank,
so `4 / 2 / 1` at a 20 mm Period resolves to `80 / 40 / 20 mm`.
`TPMS_UI_TRACE` stays opt-in and disabled by default. Records include resolved
semantic ID, control generation, restore trigger, core generation count, live
and stored banks, and Preview restore outcome. Tracing has no geometry or event
side effects.

The finalized event path constructs the immutable request before presenting
diagnostics. `GyroidVolumeRequest.domain` is the single resolved Domain snapshot
for that event; both Effective Cells/Calculated Dimensions and the queued
Preview use it. Diagnostics never reread Fusion controls, and no later Preview
step rewrites their text. This also places the TextBox assignment after the
last value validation in the synchronous `inputChanged` handler, without event
loop pumping or redraw delays.

## Compatibility

Sprint 38 TPMS fields, Sprint 39 domain mathematics, Sprint 40 Preview
coordinator behavior, Sprint 41 Samples per Cell derivation, canonical Explicit
Resolution digests, extraction, topology, and full-resolution Apply behavior
are unchanged.

## Known constraints

Generation remains synchronous and MeshBody-only. Preview restoration depends
on a previously cached successful mesh. Native Fusion can still emit nested
events, but stale generations and restoration-time events are explicitly
ignored. Real Fusion acceptance is required before the issue is considered
closed.

## Manual Fusion acceptance checklist

- [x] Enable `TPMS_UI_TRACE` in a fresh TPMS Volume command.
- [x] Select Cell Count, Period 20 mm, and Cells `4 / 2 / 1`.
- [x] Confirm calculated dimensions are `80 / 40 / 20 mm`.
- [x] Confirm the Preview represents `4 / 2 / 1` cells.
- [x] Confirm Samples per Cell 64 with Standard Preview rejects 917,329 samples.
- [x] Return Samples per Cell to 12 and confirm recovery.
- [x] Store Dimensions `65 / 40 / 25 mm`, switch modes ten times, and confirm
  both banks retain their values.
- [x] Repeat with Auto Preview on and off; test manual Preview.
- [x] Expand and collapse Quality and Advanced with a valid Preview.
- [x] Confirm the Preview remains visible and trace core generation count does
  not increase for display-only events.
- [x] Apply one permanent MeshBody, then verify Cancel and add-in stop remove
  only owned temporary bodies.
- [x] Save the complete `TPMS_UI_TRACE` output for review.

Real Fusion acceptance passed on macOS (2026-08-11) across two passes: a full
untraced pass covering every checklist step including ten Domain Mode
switches, and a traced re-run archived as
[`evidence/sprint42_tpms_ui_trace.txt`](evidence/sprint42_tpms_ui_trace.txt)
(564 lines, seq 1–373 plus command output). The trace records Cell Count
`4 × 2 × 1` at Period 20 mm resolving to `80 × 40 × 20 mm`; the Samples per
Cell 64 Standard Preview rejection at exactly 917,329 samples with the
previous valid Preview retained, and recovery at 12; the Dimensions bank
`65 × 40 × 25 mm` and Cell Count bank `4 / 2 / 1` retained across every
recorded Domain Mode transition; a cached-body restoration
(`cached_body_restore_end`, `restored: true`) with the core generation count
unchanged; and one permanent MeshBody on Apply. All 18 `display_only`
`input_changed` events (Quality and Advanced group expand/collapse) show
`preview_request_produced: false`, and the core generation count never
increments between consecutive display-only events — every increment in the
trace is attributable to an explicit geometry Preview request.
