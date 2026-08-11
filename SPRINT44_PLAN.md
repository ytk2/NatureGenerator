# Sprint 44 Plan: Release Consolidation v0.12.0

## Goal

Consolidate the unreleased Sprint 14–43 work into a documented, taggable
v0.12.0 release baseline with accurate release history and add-in metadata.

## Deliverables

- RELEASES.md entries for v0.11.0 (Generator Variants, retroactive record) and
  v0.12.0 (Procedural Lab and TPMS Volume consolidation)
- v0.12.0 release notes covering: Rock family architecture and diversity, preset
  registry, Bone and Crystal presets, natural material framework, Procedural Lab
  (Pass Through, Noise Displacement, Subdivision, Voronoi Surface, Gyroid
  Surface, Smooth / Relax, three-slot Operator Stack), and TPMS Volume (Gyroid,
  Schwarz P, Diamond, Neovius, domain sizing, samples per cell, preview quality,
  boundary closure, wall thickness, interactive UI)
- NatureGenerator.manifest version bump from 0.1.0 to 0.12.0
- README.md and ROADMAP.md stable-baseline references updated to v0.12.0 (worded
  so they become true once the tag is created after merge)
- full automated validation suite run recorded in the PR description
- Sprint 44 design record (docs/SPRINT44_DESIGN.md) listing the release evidence
  per docs/RELEASING.md, with the Sprint 42 TPMS manual acceptance checklist
  called out as the remaining pre-tag gate

## Exclusions

No generator or operator algorithm change, no new features, no installer or
packaging work, no GitHub Release page, no tag creation inside the sprint branch
(tagging happens on the merge commit per docs/RELEASING.md), and no rewriting of
existing tagged history.

## Status

Implementation and automated validation are complete. The Sprint 42 TPMS manual
acceptance and the post-merge v0.12.0 tag remain as release gates.
