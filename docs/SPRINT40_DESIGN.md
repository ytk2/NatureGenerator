# Sprint 40 Design — Interactive TPMS UI/UX

## Summary

TPMS Volume now uses native Fusion input groups and enabled-by-default Auto
Preview. A Fusion-independent coordinator compares effective request identity,
coalesces native events, and prevents re-entrant generation. A transactional
Preview owner keeps the last valid body visible while a candidate is generated
and inserted.

No scalar field, sampling, extraction, boundary closure, numerical correction,
topology validation, safety limit, or geometry ordering changed.

## UI organization

The command creates four real `GroupCommandInput` controls in fixed order:

| Group | Default | Inputs |
| --- | --- | --- |
| TPMS / Geometry | expanded | TPMS Type, Geometry Mode, conditional Wall Thickness, Boundary Mode |
| Domain | expanded | Domain Mode, active sizing bank, Period, diagnostics |
| Quality | collapsed | Preview Quality, Resolution X/Y/Z |
| Advanced | collapsed | Iso Value, Phase X/Y/Z |

Common inputs keep stable IDs. Domain remains a flat native group:

```text
Domain
  Domain Mode
  active Width / Depth / Height
    or active Cells X / Y / Z
  Period
  active read-only diagnostics
```

An explicit command-session `TPMSParameterBankState` captures raw values for
Width/Depth/Height and Cells X/Y/Z independently. Only the active three Fusion
controls exist. Each switch recreates them from state with monotonically
increasing mode-specific IDs, while request fields retain stable semantic
names. Read-only diagnostics never write to
either bank, and Period remains shared. Wall Thickness remains a live hidden
control and survives Geometry Mode switching.

The state object—not hidden Fusion controls—is authoritative. It also records
the active Domain Mode and an exception-safe command-local transition guard.
A mode transition follows this exact order:

```text
snapshot previous active bank
    -> update active mode
    -> enter transition guard
    -> delete only the outgoing three editable controls
    -> increment the bank generation
    -> create three destination controls with fresh IDs
    -> initialize directly from authoritative destination state
    -> verify the new controls' readback
    -> ignore events carrying obsolete removed-control IDs
    -> update diagnostics
    -> construct one final active-bank Preview request
    -> leave guard in finally
```

Two rejected approaches are recorded from real Fusion. Hidden integer spinners
retained correct Python values while repainting stale values. The subsequent
always-live nested-bank design caused Cell Count children and all lower
top-level Preview controls to disappear; initial Preview and OK output also
failed. Fusion therefore does not own inactive bank state and no simultaneous
nested bank groups remain. Python state is authoritative, and only one flat
bank is instantiated at a time.

A bank-control event arriving before the Domain Mode handler is
also ignored when it does not belong to the state object's current active
mode. The outer transition is consequently the only event that requests
Preview.

For deterministic tests, every bank event records its input ID,
classification, active mode before/after, both banks before/after, whether
controls were restored, and whether a guarded event was ignored.

Wall Thickness, Period, and Iso Value retain their existing native unit-aware
numeric controls. Fusion sliders were not used because a slider-only interface
would weaken precise keyboard entry across the released ranges, complicate
unit behavior, and reduce mock fidelity. All ranges and units remain unchanged.

## Exact Fusion event model

```text
inputChanged
    -> update generic visibility and read-only diagnostics
    -> construct and validate immutable Preview request
    -> compare effective identity and retain newest pending request

Fusion native executePreview
    -> consume at most one newest pending request
    -> generate and insert candidate synchronously
    -> promote candidate only after successful insertion
```

The implementation relies only on Fusion's normal `inputChanged` followed by
`executePreview` lifecycle. It does not invoke Preview programmatically and
does not use threads, async work, timers, sleeps, polling, or
`adsk.doEvents`. Consequently this is deterministic event coalescing, not a
true time-based debounce. Changes received before the next native
`executePreview` replace the pending request; once synchronous generation has
started, Fusion cannot accept a concurrent generation.

## Auto Preview and manual fallback

Auto Preview is a native Boolean input and defaults to enabled. Every valid
geometry-affecting input event records the newest request. Display-only
diagnostic and group-expansion events are ignored.

With Auto Preview disabled, changes mark the displayed Preview outdated but do
not arm automatic generation. The last valid body stays visible. The existing
Preview button remains available and creates a manual pending request,
including after an automatic failure.

Temporary invalid input clears the pending request, leaves the current body
untouched, and reports the validation error in the read-only Preview Status
control. A later valid edit automatically recovers when Auto Preview is on.
Automatic edit failures use status and application logging rather than modal
dialogs; explicit manual Preview failures may show one actionable modal.

## Effective identity and coalescing

`TPMSPreviewIdentity` contains exactly the effective geometry inputs:

- TPMS Type
- Geometry Mode and Wall Thickness only for Thickened
- resolved Width, Depth, and Height
- Period and Iso Value
- effective Preview resolution after Draft/Standard/Final scaling
- Phase X/Y/Z
- Boundary Mode

Domain Mode and inactive input-bank values are intentionally excluded.
Equivalent Dimensions and Cell Count requests therefore share an identity when
they resolve to the same physical domain. Surface ignores inactive Wall
Thickness. Preview Quality is represented by effective resolution, so two
different nominal combinations producing the same sample grid do not
regenerate. Diagnostics are absent. Identity comparison never changes geometry
ordering or digests.

## Input-event classification

Every `inputChanged` ID is classified before the broad parameter prefix:

- geometry-affecting metadata inputs
- Auto Preview policy
- manual Preview
- display-only native group expansion
- read-only domain diagnostics
- unrelated inputs

This ordering is significant because native group IDs also begin with
`gyroidVolume_`. Group expansion and diagnostics never validate geometry,
change identity, alter bank state, mark the Preview outdated, or enqueue core
generation. Auto Preview changes policy only.

## Temporary real-Fusion UI trace

The root-level **TPMS UI Trace** Boolean is an opt-in diagnostic and defaults
to disabled. It does not participate in request identity or geometry. When
enabled, concise single-line JSON records are written through `app.log` to
Fusion's Text Commands panel with the prefix `TPMS_UI_TRACE`. There is no file
output, timer, thread, async work, sleep, polling, or event-loop pumping.

Each relevant `inputChanged` record includes its monotonically increasing
sequence, ID, classification, visibility/enabled state, nested-event flag,
accept/ignore decision and reason, Preview-request result and effective
identity, plus before/after snapshots of:

- selected Domain Mode
- state-owned active mode
- restoration-guard depth
- both stored banks
- all six live bank controls

Stage records cover command initialization when tracing is enabled, outgoing
snapshot, active-mode transition, bank replacement begin/end, old and new
generation-specific IDs, active live values, both stored banks, diagnostic
updates, Preview generation and transactional replacement, destroy cleanup,
and effective Preview request count. Tracing is intentionally temporary
evidence collection. The flat-control replacement remains pending real Fusion
acceptance and is not
claimed fixed by automated tests.

### Required trace reproduction

1. Start a fresh TPMS Volume command.
2. Enable TPMS UI Trace.
3. Select Dimensions.
4. Enter 65 / 40 / 25.
5. Switch to Cell Count.
6. Enter 3 / 2 / 1.
7. Switch to Dimensions.
8. Verify 65 / 40 / 25.
9. Switch to Cell Count and observe 3 / 2 / 1 versus 1 / 1 / 1.
10. Repeat the switch three additional times.
11. Repeat once with Auto Preview enabled.
12. Repeat once with Auto Preview disabled.
13. Copy every `TPMS_UI_TRACE` line from Text Commands.

## Transactional Preview ownership

Replacement follows this order:

1. keep the current command-owned Preview
2. validate and generate the candidate
3. insert and validate the candidate MeshBody
4. promote the candidate
5. delete the previous Preview

Generation or insertion failure deletes a returned partial/invalid candidate
and retains the current body. Successful replacement leaves one valid Preview;
two temporary bodies may be owned only during the promotion boundary. Apply,
Cancel/destroy, and add-in stop delete current and candidate references.
Unrelated and permanent bodies are never owned by this controller.

Fusion may invalidate a prior `executePreview` transaction when any command
input changes, including a policy checkbox or group expansion. The controller
therefore retains the last successfully generated immutable `TriangleMesh` and
name for the command lifetime. If Fusion reports the owned body invalid during
the following native `executePreview`, the adapter reinserts that exact cached
mesh before doing anything else. This is MeshBody restoration, not scalar-field
sampling or mesh regeneration. It preserves visibility for policy/display-only
events while Apply still executes separately at full resolution.

Apply deliberately regenerates through the Apply request. It always uses full
Resolution X/Y/Z and never reuses Draft, Standard, Final Preview, stale, or
earlier-state geometry. The existing Preview is removed only after permanent
insertion succeeds, preventing a blank viewport on Apply failure.

## Status

The read-only native status input and Fusion log distinguish requested,
generating, updated, identical/coalesced, invalid, retained-after-failure,
outdated, Apply-generating, Apply-completed, and Apply-failed states. Repeated
unchanged status text is not logged again.

## Automated interaction measurements

Local development-machine measurements used the default 60 mm Gyroid,
Surface + Open, requested 40³ resolution. Each number is an observation, not a
Fusion performance guarantee:

| Operation | Faces | Time |
| --- | ---: | ---: |
| Draft Preview (effective 20³) | 29,412 | 1.002 s |
| Standard Preview (effective 30³) | 69,516 | 2.602 s |
| Final Preview (effective 40³) | 126,684 | 4.997 s |
| Apply (full 40³) | 126,684 | 4.915 s |
| test-double candidate allocation | n/a | 0.000166 ms median |
| transactional replacement + cleanup | n/a | 0.001148 ms/operation |

The coordinator rapid-change fixture observed 2 input-change events, 1 actual
generation, and 0 identical skips because only the newest request was
consumed. The identity-return fixture exercises repeated values and cancellation
back to the displayed request, recording at least 2 identical skips and no
extra generation. Candidate ownership peaked at 2 during replacement and
returned to 1 after success and 0 after cleanup.

Real Fusion MeshBody insertion time cannot be measured faithfully by the
ordinary-Python test double. The command continues to log actual insertion
time for manual acceptance. Scenarios tested automatically include single and
rapid changes, identical values, equivalent Domain Modes, TPMS changes,
failure/recovery, disabled Auto Preview with manual Preview, transactional
cleanup, and full-resolution Apply after reduced-quality Preview.

## Automated validation

- focused Sprint 38/39/40 TPMS UI, trace, and Fusion lifecycle suite: 207
  tests passed with warnings treated as errors
- complete suite: 503 tests passed with warnings treated as errors
- Python compilation: 137 files passed
- Fusion dependency boundary and standard-library-only scans: passed
- prohibited concurrency/event-workaround scan: passed
- generated-artifact, TODO/debug-code, documentation, and `git diff --check`
  scans: passed
- released canonical digest fixtures: unchanged

## Known limitations

- coalescing occurs only between native Fusion events; there is no time window
- generation remains synchronous, non-interruptible, and cannot be cancelled
- a candidate and current Preview coexist briefly during successful insertion
- no scalar-grid or generated-variant cache is retained; only the current
  immutable Preview mesh is retained for Fusion transaction restoration
- Fusion does not expose a reliable progress callback for the synchronous core
- numeric controls remain numeric rather than sliders by design
- output remains MeshBody-only

### Deferred real-Fusion findings — 2026-08-02

Real Autodesk Fusion testing on macOS confirmed that the command opens with
the intended four groups, produces Preview MeshBodies, recreates only the
selected three Domain controls, and retains independently edited Dimensions
and Cell Count values across mode changes. A discovered presentation defect
where recreated Dimensions displayed centimeters was corrected by constructing
their Fusion `ValueInput` expressions in millimeters; 65 / 40 / 25 mm then
remained in millimeters across subsequent mode changes.

Two host-specific behaviors remain deferred:

1. Fusion invalidates the current temporary Preview transaction when Quality
   or Advanced is expanded or collapsed. Display-only group events are ignored
   by the coordinator, so no restoration pass is armed and the Preview becomes
   invisible until a later Preview-producing action.
2. Although the Python-owned banks retained tested values such as Dimensions
   65 / 40 / 25 and Cell Count 3 / 2 / 1, repeated native deletion and creation
   of the active three controls remains a fragile Fusion UX boundary.

These findings are recorded rather than hidden by automated test-double
results. Sprint 40 is closed with the limitations accepted for now. A future
host-integration sprint may restore the cached Preview for display-only events
and revisit Domain Mode presentation without changing the released geometry
contract.

## Manual Fusion acceptance checklist

- [ ] TPMS / Geometry is visible and expanded
- [ ] Domain is visible and expanded
- [ ] Quality is collapsed and opens correctly
- [ ] Advanced is collapsed and opens correctly
- [ ] common controls are usable without excessive scrolling
- [ ] conditional Wall Thickness and sizing-bank controls appear correctly
- [ ] Auto Preview defaults to enabled
- [ ] editing Width/Depth/Height updates Preview
- [ ] editing Cells X/Y/Z updates Preview
- [ ] editing Period updates Preview
- [ ] editing Iso Value updates Preview
- [ ] editing Phase X/Y/Z updates Preview
- [ ] changing TPMS Type updates Preview
- [ ] changing Geometry Mode updates Preview
- [ ] changing Domain Mode updates Preview
- [ ] changing Boundary Mode updates Preview
- [ ] changing Preview Quality updates effective detail
- [ ] identical input does not visibly regenerate unnecessarily
- [ ] old Preview stays visible until the new one is ready
- [ ] successful replacement leaves one Preview
- [ ] failed Preview retains the last valid Preview
- [ ] correcting invalid input recovers automatically
- [ ] repeated edits leave no stale bodies
- [ ] precise numeric entry remains available
- [ ] Dimensions and Cell Count values survive mode switching
- [ ] Wall Thickness survives Surface/Thickened switching
- [ ] read-only diagnostics remain correct
- [ ] Draft is coarse, Standard intermediate, and Final full resolution
- [ ] Apply always generates full requested resolution
- [ ] Apply creates one permanent MeshBody
- [ ] Cancel, destroy, and add-in stop remove owned temporary bodies
- [ ] no source or unrelated geometry is modified
- [ ] Gyroid, Schwarz P, Diamond, and Neovius work
- [ ] Surface/Thickened, Open/Cap, and Dimensions/Cell Count work
- [ ] Sprint 38 corrected numerical cases still work
- [ ] Generate Nature and Procedural Lab remain operational

### Focused manual correction checks

- [ ] start a fresh TPMS Volume command
- [ ] Preview button, Auto Preview, and Preview Status are visible
- [ ] initial automatic Preview appears
- [ ] Dimensions initially shows Width/Depth/Height
- [ ] set Dimensions to 65/40/25 mm
- [ ] switch to Cell Count and set 3/2/1
- [ ] Cell Count shows Cells X/Y/Z and no Dimensions controls
- [ ] switch between modes at least ten times and visually verify both banks
- [ ] change Dimensions to 80/45/30 and confirm Cell Count remains 3/2/1
- [ ] change Cell Count to 4/3/2 and confirm Dimensions remains 80/45/30
- [ ] repeat the complete sequence with Auto Preview enabled
- [ ] repeat the complete sequence with Auto Preview disabled
- [ ] generate a Preview
- [ ] disable Auto Preview and confirm the Preview remains visible
- [ ] edit while disabled and confirm the old Preview remains visible
- [ ] confirm status reports Preview outdated
- [ ] press manual Preview and confirm transactional replacement
- [ ] re-enable Auto Preview and confirm only the newest changed request runs
- [ ] expand and collapse every group without losing or regenerating Preview
- [ ] confirm Boundary Mode appears in TPMS / Geometry
- [ ] confirm Advanced contains only Iso Value and Phase X/Y/Z
- [ ] confirm Open and Cap still work
- [ ] confirm failed Preview retains the last-known-good Preview
- [ ] confirm repeated updates leave exactly one Preview after completion
- [ ] confirm OK creates exactly one permanent MeshBody
- [ ] confirm Cancel and add-in stop clean owned temporary bodies
- [ ] confirm all four TPMS types and both Domain Modes remain operational
- [ ] confirm matching resolved Dimensions and Cell Count are geometrically equivalent
- [ ] start a fresh command with documented default values
- [ ] verify at most one effective Preview request per completed mode switch
