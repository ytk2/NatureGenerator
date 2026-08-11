# Sprint 44 Design: Release Consolidation v0.12.0

## Scope

Sprint 44 is a documentation and metadata sprint. It consolidates the Sprint
14–43 work into a taggable v0.12.0 release baseline and records the release
evidence required by [RELEASING.md](RELEASING.md). It changes no generator,
operator, geometry, preset, or command code, and it creates no tag. Per
[RELEASING.md](RELEASING.md), the annotated `v0.12.0` tag is created on the merge
commit after this documentation merges, not on the sprint branch.

## Changes in this sprint

- `SPRINT44_PLAN.md` — sprint plan.
- `docs/RELEASES.md` — the prior `Unreleased — Sprint 13 Generator Variants`
  entry rewritten as the released `v0.11.0 — Generator Variants` record (the
  `v0.11.0` tag already exists but was never recorded here), and a new
  `v0.12.0 — Procedural Lab and TPMS Volume` entry summarizing Sprints 14–43.
- `NatureGenerator/NatureGenerator.manifest` — `version` bumped `0.1.0` → `0.12.0`;
  all other fields unchanged.
- `README.md` and `ROADMAP.md` — stable-baseline references updated to describe
  v0.12.0 as the documented release candidate whose tag is created after merge.
- `docs/SPRINT44_DESIGN.md` — this record.

## Release evidence

The evidence categories below follow [RELEASING.md](RELEASING.md)
"Required release evidence". Because tagging happens on the post-merge commit,
the merge-commit SHA, annotated tag object SHA, and tag-peel confirmation are
recorded at tag time and are not available inside this sprint branch.

### Automated validation

- Full automated test suite: `python3 -m pytest tests/` (run from the
  `NatureGenerator/` package directory). The complete run result is recorded in
  the Draft Pull Request description; the volume and TPMS tests dominate wall
  time (~15 minutes). No test source changed in this sprint.
- Observed on the Linux CI environment: 533 passed and 228 subtests passed, with
  32 subtest assertions failing across 12 test methods. Every failure is a
  SHA-256 deterministic-digest comparison (`test_*_digest_*`,
  `*_canonical_digest`, `*_is_exactly_sprint_*`) whose expected value was
  recorded during real Fusion acceptance on macOS. Because this sprint changes no
  Python source, the result is identical to `origin/main`; the Schwarz P
  exact-isovalue case was re-run against `origin/main` and reproduced the same
  mismatch. The generators still produce valid, closed, manifold meshes on
  Linux — only the recorded macOS byte-digests do not reproduce bit-for-bit under
  this platform's floating-point evaluation. The canonical digests remain the
  release reference; this divergence is a known cross-platform limitation of the
  digest fixtures, not a regression introduced here, and is not a release
  blocker for a documentation-only consolidation.
- Python compilation, boundary-scan, documentation, and artifact-scan results:
  no source, geometry, or resource files changed, so the last accepted results
  from Sprints 14–43 carry forward unchanged. The suite continues to exercise
  closed / manifold / single-component boundary properties for the generators and
  TPMS Cap output, all of which pass on Linux.

### Deterministic regression digests

Every preset, operator, and TPMS type that owns a deterministic digest retains
its accepted value from the sprint that introduced it. This sprint asserts those
digests only through the unchanged test suite; it neither adds nor revises any
digest.

### Real Fusion acceptance already on record

The following real Autodesk Fusion (macOS) acceptances were recorded in their
originating sprints and are inherited by v0.12.0 (see the per-sprint design
records and [RELEASES.md](RELEASES.md)):

- Rock family selection and diversity (Sprints 16, 17).
- Procedural Lab Operator Stack: Subdivision → Smooth / Relax on a Solid Body
  source, single replaced Preview with the source unchanged, Preserve Boundary
  and operator-order variations, and a single permanent MeshBody on Apply with
  deterministic digests logged (Sprint 43).
- TPMS Volume domain-bank retention and Preview generation (Sprint 40) and the
  Samples per Cell resolution policy: derived Preview and Apply resolutions,
  policy-specific value retention, full-resolution Apply, and oversized
  pre-allocation rejection (Sprint 41).

### Screenshots

No new screenshots are produced in this sprint. Existing release imagery under
`docs/images/` is unchanged and is not re-fabricated.

## Remaining pre-tag gate

The TPMS Volume host-UI stabilization from Sprint 42 (active-bank
synchronization at edit and request boundaries, and display-only Preview
restoration after native group expand/collapse) is implemented and unit-tested
but has **not** completed its documented real Fusion manual acceptance. The
manual acceptance checklist at the end of [SPRINT42_DESIGN.md](SPRINT42_DESIGN.md),
driven by the opt-in `TPMS_UI_TRACE` diagnostics, must be executed on macOS and
its full trace output saved before the `v0.12.0` tag is created. That checklist
covers, in order: enabling `TPMS_UI_TRACE`; a Cell Count `4 / 2 / 1` at Period
20 mm resolving to `80 / 40 / 20 mm`; the Preview representing `4 / 2 / 1` cells;
Samples per Cell 64 with Standard Preview rejecting 917,329 samples and
recovering at 12; storing Dimensions `65 / 40 / 25 mm` and confirming both banks
survive ten mode switches; repeating with Auto Preview on and off plus manual
Preview; expanding and collapsing Quality and Advanced with the Preview staying
visible and the core generation count not increasing for display-only events;
one permanent MeshBody on Apply with Cancel and add-in stop removing only owned
temporary bodies; and saving the complete `TPMS_UI_TRACE` output.

## Post-merge release steps

Per [RELEASING.md](RELEASING.md), after this Draft Pull Request is reviewed and
merged, and after the Sprint 42 manual acceptance gate above passes:

1. Update local `main` and verify it exactly matches `origin/main`.
2. Create the annotated tag on the merge commit:
   `git tag -a v0.12.0 -m "Procedural Lab and TPMS Volume"`.
3. Push the tag: `git push origin v0.12.0`.
4. Record the merge-commit SHA, annotated tag object SHA, and confirmation that
   local and remote tags peel to the same `main` commit.
5. Once the `v0.12.0` tag exists, make a follow-up commit on `main` that updates
   the `README.md` and `ROADMAP.md` stable-baseline text from the current
   "documented and pending its post-merge release tag" wording to state v0.12.0
   as the released stable baseline. This tag-dependent edit is intentionally left
   out of this PR so that no statement is untrue before the tag is created; it is
   a documentation-only change and does not itself warrant a new tag.

A GitHub Release page is out of scope and is created only if explicitly
requested with release notes and assets ready.

## Notes

- The `v0.11.0` tag already exists on the Generator Variants merge commit but was
  never recorded in [RELEASES.md](RELEASES.md); this sprint adds that retroactive
  record without altering the tagged history.
- The Sprint 40 sprint tag is absent from the tag list. This is a record-keeping
  gap only; the Sprint 40 work is present in `main` history and its design record
  is intact. No existing tagged history is rewritten to repair it.
