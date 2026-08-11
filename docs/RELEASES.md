# Release History

This history is maintained on the current development branch. Release tags are
immutable recovery points; later documentation updates describe those releases
without becoming part of their tagged commits.

## v0.12.0 — Procedural Lab and TPMS Volume

Consolidates the Sprint 14–43 work into a single release baseline. No generator
or operator algorithm changed in this consolidation; it records history, add-in
metadata, and stable-baseline documentation for the accumulated work. The
`v0.12.0` tag is created on the merge commit after this documentation merges,
per [RELEASING.md](RELEASING.md).

### Nature Library presets and architecture

The Rock generator was reworked into multi-scale boulder silhouettes with
Roughness controlling broad form, facets, ridges, and surface breakup, and was
factored into an immutable Rock Family architecture with separate Macro Shape,
Facet Layout, and Surface Detail stages. Smooth, Weathered, Rugged, and River
Stone were joined by Granite, Basalt, Broken Rock, and, later, Classic, Layered,
Weathered, and River Rock, all produced through stage parameter tuning while
preserving each earlier family's exact regression digest and deterministic
watertight topology.

A generic Preset Registry replaced Rock-specific Family presentation: immutable
preset-to-Family definitions are composed in one application catalog, and
Sponge, Coral, Bark, and Root were migrated onto it (Classic Sponge replaced the
boundary-clipped sheet with a closed porous solid; Classic Coral and Classic
Root added deterministic Seed-dependent variation). Two new presets were added:
Bone, a curved variable-radius long-bone implicit solid with asymmetric rounded
ends, and Crystal, an elongated irregular polygonal prism with a tapered
termination. Every preset requires deterministic, watertight, manifold,
single-component output. A renderer-neutral `GeneratedAsset` wrapper and a shared
`NaturalMaterial` catalog (Asset Browser category and keyword metadata,
standardized Form and Generation parameter groups) were added around the
existing meshes without changing geometry.

### Procedural Lab

Procedural Lab is a separate Fusion command that adapts one selected solid or
mesh into the existing immutable `TriangleMesh` and runs a registered operator
pipeline, isolating the source geometry and Nature Library preview ownership. The
operator set is: Pass Through (deterministic identity, proving Preview and Apply
end to end), Noise Displacement (object-space fractal value noise along
area-weighted normals), Subdivision (four-way midpoint split, levels 1–5, guarded
by separate Preview and Apply face limits), Voronoi Surface (deterministic
jittered lattice sites with distance-based boundary masks), Gyroid Surface (an
analytical surface deformation with Period, signed Amplitude, Threshold, Band
Width, phase, and Invert), and Smooth / Relax (deterministic two-pass Jacobi
relaxation with optional boundary preservation). A three-slot Operator Stack runs
active stages top to bottom with independent per-slot parameters, preserving the
single-operator APIs. All operators route through MeshBody-only Preview and Apply
and reject excessive work before allocation.

Real Fusion acceptance on macOS was recorded for the Operator Stack: a
Subdivision → Smooth / Relax stack on a Solid Body source produced a single
replaced Preview with the source unchanged, Preserve Boundary and operator-order
variations behaved as designed, and Apply inserted one permanent MeshBody with
deterministic digests logged.

### TPMS Volume

TPMS Volume is a third independent Fusion command that samples an analytical
triply periodic minimal surface field in a rectangular voxel domain and extracts
an indexed surface through the existing marching-tetrahedra core. It began as a
Gyroid volume reported honestly as open at the bounds, then gained metadata-driven
Open and Cap boundary closure (watertight, manifold, consistently wound), Surface
and Thickened wall modes driven by the analytical world-space gradient, and Draft
/ Standard / Final Preview Quality with pre-allocation cost estimates and
stage-level timings. The pipeline was generalized into a registry-driven TPMS
family covering Gyroid, Schwarz P, Diamond, and Neovius, with explicit
normalization and analytical gradients per type. Domain sizing offers Dimensions
and Cell Count modes; a Samples per Cell resolution policy derives per-axis
resolution from the resolved physical cell count alongside the default independent
Resolution policy. An interactive UI organizes inputs into four native
collapsible groups with enabled-by-default Auto Preview, request coalescing, and
transactional Preview replacement. Distinct Preview and Apply sample limits are
enforced before allocation, and Apply always regenerates at full resolution.

Real Fusion acceptance on macOS was recorded for domain-bank retention and
Preview generation (Sprint 40) and for the Samples per Cell policy: derived
Preview and Apply resolutions, policy-specific value retention, full-resolution
Apply, and oversized pre-allocation rejection were observed (Sprint 41).

### Acceptance status and known limitations

The TPMS Volume host-UI stabilization (Sprint 42 — active-bank synchronization
and display-only Preview restoration after native group events) passed its
documented real Fusion manual acceptance on macOS on 2026-08-11, clearing the
final pre-tag gate. The full `TPMS_UI_TRACE` output is archived as
[`evidence/sprint42_tpms_ui_trace.txt`](evidence/sprint42_tpms_ui_trace.txt);
see [SPRINT42_DESIGN.md](SPRINT42_DESIGN.md) for the checked acceptance
checklist and the recorded evidence. TPMS generation remains
synchronous and MeshBody-only; Preview restoration depends on a previously cached
successful mesh. Selected Body clipping, BRep conversion, remeshing, and print
analysis remain future work. Preset names describe parameter configurations, not
biological, species, or scientific realism.

## v0.11.0 — Generator Variants

Adds immutable curated parameter configurations for Sponge, Coral, Rock, Bark,
and Root, plus a generic Variant dropdown and Custom editing state. Variants flow
through the existing Preview and OK request paths and do not alter generator
algorithms. Names describe parameter configurations rather than biological or
species realism.

Real Fusion acceptance on macOS verified one filtered Variant dropdown, named
parameter application, explicit Preview and replacement, Custom transition
after editing, Rock/Bark/Root switching, OK, Cancel, and clean event lifecycle.
Visual checks covered Rock Smooth, Rock Rugged, Rock Custom, Bark Grooved, and
Root Dense; they do not represent visual inspection of every Variant. Sprint 13
is released as v0.11.0.

## v0.10.0 — Interactive Preview Foundation

Added an explicit Preview button,
temporary preview-body ownership, deterministic request reuse, safe replacement,
transactional preview insertion, final regeneration, and Destroy/stop cleanup.
Preview resolution is capped at each preset's existing default Resolution.
Automatic preview and background generation are intentionally not included.

Real Fusion acceptance on macOS verified the explicit Preview button, viewport
and Browser display, replacement after Cell Size changes, OK finalization,
Cancel cleanup, and absence of orphaned bodies or duplicate controls. The
observed Sponge preview at resolution 17 contained 5,684 vertices and 10,944
faces and completed in approximately 0.25–0.27 seconds.

## v0.9.0 — Root Generator and Public Project Foundation

Development on `feature/root-generator` adds a deterministic connected Root
system with Length, Root Radius, Branch Count, Branching, Spread, Taper,
Gravity, Seed, and Resolution controls. It also establishes public vision,
getting-started, gallery, and release-process documentation. Root completed real
Fusion acceptance and is part of v0.9.0.

Real Fusion acceptance on macOS verified all nine Root inputs, creation of
`NatureGenerator Root` MeshBodies, parameter-dependent geometry, and clean
command startup without duplicate controls. Observed runs produced 6,568
vertices and 13,136 faces in approximately 2.498 seconds, and 7,452 vertices and
14,900 faces in approximately 3.941 seconds. These runs do not represent an
exhaustive test of every parameter combination.

Root v1 is structurally successful but can resemble a simplified branching
pipe or stylized root rather than a botanically realistic root system. Natural
branching angles, hierarchical thickness, finer terminal roots, ground
interaction, and space-colonization growth remain future work. No botanical
simulation or species reproduction is claimed.

## v0.8.0 — Bark Generator

Real Fusion acceptance on macOS verified Bark preset inputs, MeshBody creation,
parameter effects, Bark Depth rejection, and command lifecycle behavior. Bark
v1 is a closed directional-groove trunk, but its visual character remains closer
to an irregular or twisted trunk than realistic fractured bark. Crack, plate,
peeling, knot, and species-specific models remain future work.

## v0.7.0 — Rock Generator

Added the deterministic watertight Rock generator, Size/Roughness/Seed controls,
and metadata-driven preset-specific Fusion inputs while preserving Sponge and
Coral behavior.

## v0.5.0 — Interactive Generation Command

**Status:** Historical stable release

### Capabilities

- NatureGenerator loads as a Fusion add-in.
- Provides the interactive **Generate Nature** command.
- Uses a Fusion-native parameter dialog.
- Generates the Sponge preset.
- Exposes Cell Size, Thickness, and Resolution controls.
- Produces a Fusion-independent `TriangleMesh`.
- Inserts the result as a Fusion `MeshBody`.
- Provides diagnostic logging and startup error reporting.

### Real Fusion validation

Validated with Autodesk Fusion on macOS:

- Generate Nature displayed successfully.
- The interactive command dialog displayed successfully.
- A Sponge `MeshBody` was generated successfully.
- Resolution 41 completed successfully.
- The observed result contained 44,396 vertices and 86,400 faces and completed
  in approximately 1.869 seconds.

![Generate Nature dialog and generated Sponge mesh](images/v0.5.0-generate-nature-dialog.png)

### Known limitations

- Sponge is the only executable preset.
- There is no live preview.
- There is no progress indicator.
- Generation is synchronous and pure Python.
- The command is currently located under Utilities > Add-Ins.
- Generated finite gyroid meshes have open crop boundaries.
- There is no smoothing or decimation.
- There is no installation package.

## v0.4.0 — First Fusion Integration

Added the first working Fusion boundary: the add-in loaded, exposed a minimal
Sponge command, executed the existing Generator Runtime, and inserted its
`TriangleMesh` as a Fusion `MeshBody`. This release also established startup
diagnostics and the add-in-loader package bootstrap.

## v0.3.0 — Generator Runtime

Added the Generator interface, explicit `GeneratorFactory`, immutable
`GeneratorResult`, and the complete Sponge preset-to-gyroid-to-mesh execution
pipeline while keeping the runtime Fusion-independent.

## v0.2.0 — Nature Preset Framework

Added immutable user-facing preset definitions, parameter metadata,
`PresetRegistry`, and `PresetFactory`. Sponge was connected to the stable
`gyroid` generator ID; Coral, Bone, Bark, and Rock remained explicitly
unavailable.

## v0.1.0 — Geometry Engine Foundation

Established the dependency-free geometry engine: scalar fields, voxel grids,
marching tetrahedra, indexed triangle meshes, validation and statistics, mesh
optimization, and STL/OBJ/PLY export foundations.
