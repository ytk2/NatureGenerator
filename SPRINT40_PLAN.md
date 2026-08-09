# Sprint 40 Plan — Interactive TPMS UI/UX

## Status

Implementation and automated validation are complete. Real Autodesk Fusion
acceptance was performed on macOS on 2026-08-02. The UI organization, initial
and edited Preview generation, independent command-session Domain banks,
active-three-control replacement, and corrected millimeter presentation were
observed working. Two host-specific interaction limitations were deliberately
deferred so development can continue in Sprint 41.

### Deferred real-Fusion limitations

- expanding or collapsing Quality or Advanced invalidates Fusion's temporary
  Preview transaction and the displayed Preview disappears until another
  Preview-producing edit or the manual Preview button restores it
- repeated Dimensions / Cell Count replacement retains the independently
  edited values, but the native control replacement experience is not yet
  considered sufficiently reliable or polished for final acceptance

The temporary `TPMS_UI_TRACE` diagnostics remain available for a later focused
host-integration fix. These limitations do not change TPMS field mathematics,
generated mesh data, Apply resolution, or permanent output.

## Goal

Make TPMS Volume faster and safer to iterate without changing any released
field mathematics, topology behavior, numerical correction, or final quality.

## Scope

- organize all inputs in four native collapsible Fusion groups
- add enabled-by-default Auto Preview through Fusion's existing
  `inputChanged` and `executePreview` events
- compare immutable effective Preview identities and coalesce redundant events
- retain the last valid Preview until a new candidate is inserted successfully
- preserve manual Preview, independent parameter banks, safety policies, and
  final Apply regeneration
- expose concise Preview and Apply status
- retain explicit Dimensions and Cell Count command-session banks
- make active Domain Mode and guarded bank replacement part of that
  command-session source of truth
- classify native group expansion and Auto Preview events separately from
  geometry inputs
- restore the last successful mesh without core regeneration if Fusion
  invalidates the prior Preview transaction
- temporarily expose disabled-by-default `TPMS_UI_TRACE` Text Commands
  diagnostics to capture the unresolved real-Fusion bank event order before
  attempting another correction
- keep both Domain banks in Python command-session state and recreate only the
  active three flat Domain controls with generation-specific IDs
- verify the complete command input set before accepting command creation
- queue one initial automatic Preview request when Auto Preview is enabled

## Exclusions

- threads, async work, timers, sleeps, polling, or `adsk.doEvents`
- time-based debounce claims
- Preview mesh caching or reuse for Apply
- sliders that remove precise unit-aware numeric entry
- TPMS formula, extraction, closure, or geometry digest changes

## Definition of done

- UI groups, identity, coordinator, transactional ownership, and cleanup have
  focused Fusion-independent tests
- invalid and failed changes keep the last valid Preview
- Apply always regenerates at full requested resolution
- released TPMS, Procedural Lab, Generate Nature, and Nature Library tests pass
- full warnings-as-errors, compilation, dependency, artifact, documentation,
  and diff checks pass
- changes remain uncommitted and unpushed for review
