"""Focused Sprint 41 tests for TPMS Samples per Cell resolution."""

from types import SimpleNamespace
import unittest

from fusion.gyroid_volume import (
    _create_parameter_inputs,
    _update_parameter_visibility,
)
from tests.test_gyroid_volume import FakeParameterInputs
from volume import (
    DomainMode,
    GyroidVolumeRequest,
    PreviewQuality,
    ResolutionPolicy,
    VOLUME_PARAMETER_DEFINITIONS,
    VolumeExecutionContext,
    VolumeSafetyLimitError,
    derive_samples_per_cell_resolution,
    estimate_volume_cost,
    generate_tpms_volume,
    preview_request_identity,
    select_volume_resolution,
    validate_volume_cost,
)


def request(**overrides):
    values = {
        "execution_context": VolumeExecutionContext.APPLY,
        "resolution_policy": ResolutionPolicy.SAMPLES_PER_CELL,
        "samples_per_cell": 12,
    }
    values.update(overrides)
    return GyroidVolumeRequest(**values)


class SamplesPerCellResolutionTests(unittest.TestCase):
    def test_explicit_is_default_and_keeps_legacy_resolution(self):
        legacy = GyroidVolumeRequest(
            resolution_x=17, resolution_y=23, resolution_z=31
        )
        self.assertIs(legacy.resolution_policy, ResolutionPolicy.EXPLICIT)
        self.assertEqual(legacy.resolution, (17, 23, 31))
        selection = select_volume_resolution(legacy)
        self.assertEqual(selection.final_resolution, (17, 23, 31))
        self.assertIsNone(selection.samples_per_cell)

    def test_exact_and_fractional_cell_formulas(self):
        self.assertEqual(
            derive_samples_per_cell_resolution((3.0, 1.0, 3.25), 12),
            (37, 13, 40),
        )

    def test_each_axis_uses_its_own_effective_cell_count(self):
        selection = select_volume_resolution(request(
            width=60.0, depth=40.0, height=20.0, period=20.0
        ))
        self.assertEqual(selection.final_resolution, (37, 25, 13))

    def test_minimum_sample_resolution_is_eight(self):
        selection = select_volume_resolution(request(
            width=1.0,
            depth=1.0,
            height=1.0,
            period=20.0,
            samples_per_cell=4,
        ))
        self.assertEqual(selection.final_resolution, (8, 8, 8))

    def test_equivalent_domain_modes_derive_equal_resolution(self):
        dimensions = request(
            domain_mode=DomainMode.DIMENSIONS,
            width=60.0,
            depth=40.0,
            height=20.0,
            period=20.0,
        )
        cells = request(
            domain_mode=DomainMode.CELL_COUNT,
            cells_x=3,
            cells_y=2,
            cells_z=1,
            period=20.0,
        )
        self.assertEqual(
            select_volume_resolution(dimensions).final_resolution,
            select_volume_resolution(cells).final_resolution,
        )

    def test_inactive_explicit_axes_do_not_affect_derived_resolution(self):
        first = request(resolution_x=8, resolution_y=9, resolution_z=10)
        second = request(resolution_x=160, resolution_y=159, resolution_z=158)
        self.assertEqual(
            select_volume_resolution(first),
            select_volume_resolution(second),
        )

    def test_inactive_samples_per_cell_does_not_affect_explicit_result(self):
        first = GyroidVolumeRequest(samples_per_cell=4)
        second = GyroidVolumeRequest(samples_per_cell=64)
        self.assertEqual(
            select_volume_resolution(first),
            select_volume_resolution(second),
        )

    def test_preview_quality_scales_after_derivation(self):
        preview = request(
            execution_context=VolumeExecutionContext.PREVIEW,
            preview_quality=PreviewQuality.STANDARD,
            width=60.0,
            depth=40.0,
            height=20.0,
            period=20.0,
        )
        selection = select_volume_resolution(preview)
        self.assertEqual(selection.final_resolution, (37, 25, 13))
        self.assertEqual(selection.effective_resolution, (28, 19, 10))
        self.assertEqual(selection.scale, 0.75)

    def test_apply_always_uses_full_derived_resolution(self):
        apply = request(
            execution_context=VolumeExecutionContext.APPLY,
            preview_quality=PreviewQuality.DRAFT,
            width=60.0,
            depth=40.0,
            height=20.0,
            period=20.0,
        )
        selection = select_volume_resolution(apply)
        self.assertEqual(selection.final_resolution, (37, 25, 13))
        self.assertEqual(selection.effective_resolution, (37, 25, 13))
        self.assertEqual(selection.scale, 1.0)

    def test_preview_identity_compares_effective_geometry_not_policy(self):
        derived = request(
            execution_context=VolumeExecutionContext.PREVIEW,
            preview_quality=PreviewQuality.FINAL,
            width=60.0,
            depth=40.0,
            height=20.0,
            period=20.0,
        )
        explicit = GyroidVolumeRequest(
            execution_context=VolumeExecutionContext.PREVIEW,
            preview_quality=PreviewQuality.FINAL,
            width=60.0,
            depth=40.0,
            height=20.0,
            period=20.0,
            resolution_x=37,
            resolution_y=25,
            resolution_z=13,
        )
        self.assertEqual(
            preview_request_identity(derived),
            preview_request_identity(explicit),
        )

    def test_cost_tracks_policy_density_resolution_and_scale(self):
        estimate = estimate_volume_cost(request(
            execution_context=VolumeExecutionContext.PREVIEW,
            preview_quality=PreviewQuality.DRAFT,
        ))
        self.assertIs(
            estimate.resolution_policy,
            ResolutionPolicy.SAMPLES_PER_CELL,
        )
        self.assertEqual(estimate.samples_per_cell, 12)
        self.assertEqual(estimate.final_resolution, (37, 37, 37))
        self.assertEqual(estimate.effective_resolution, (19, 19, 19))
        self.assertEqual(estimate.preview_scale, 0.5)
        self.assertEqual(estimate.total_scalar_samples, 19 ** 3)

    def test_derived_generation_is_deterministic(self):
        derived = request(
            domain_mode=DomainMode.CELL_COUNT,
            cells_x=1,
            cells_y=1,
            cells_z=1,
            samples_per_cell=12,
        )
        first = generate_tpms_volume(derived)
        second = generate_tpms_volume(derived)
        self.assertEqual(first.digest, second.digest)
        self.assertEqual(
            first.cost_estimate.effective_resolution, (13, 13, 13)
        )

    def test_oversized_derived_resolution_is_not_clamped_and_rejects(self):
        oversized = request(
            width=500.0,
            depth=500.0,
            height=500.0,
            period=1.0,
            samples_per_cell=64,
        )
        estimate = estimate_volume_cost(oversized)
        self.assertEqual(
            estimate.final_resolution, (32001, 32001, 32001)
        )
        with self.assertRaisesRegex(
            VolumeSafetyLimitError,
            r"Resolution Policy samples_per_cell, Samples per Cell 64.*"
            r"32001 × 32001 × 32001.*active limit",
        ):
            validate_volume_cost(oversized, estimate)


class SamplesPerCellFusionMetadataTests(unittest.TestCase):
    def setUp(self):
        self.inputs = FakeParameterInputs()
        self.adsk_core = SimpleNamespace(
            DropDownStyles=SimpleNamespace(
                TextListDropDownStyle="text-list"
            ),
            ValueInput=SimpleNamespace(
                createByString=lambda expression: SimpleNamespace(
                    value=float(expression.split()[0]) / 10.0
                )
            ),
        )
        self.controls = _create_parameter_inputs(
            self.inputs, self.adsk_core, VOLUME_PARAMETER_DEFINITIONS
        )

    def _select_policy(self, label):
        control = self.controls["resolution_policy"]
        control.selectedItem = next(
            item for item in control.listItems.items if item.name == label
        )
        _update_parameter_visibility(
            self.controls, VOLUME_PARAMETER_DEFINITIONS
        )

    def test_explicit_and_samples_per_cell_visibility_preserves_values(self):
        self.controls["resolution_x"].value = 77
        self.controls["samples_per_cell"].value = 24
        self._select_policy("Explicit Resolution")
        self.assertTrue(self.controls["resolution_x"].isVisible)
        self.assertFalse(self.controls["samples_per_cell"].isVisible)
        self._select_policy("Samples per Cell")
        self.assertFalse(self.controls["resolution_x"].isVisible)
        self.assertTrue(self.controls["samples_per_cell"].isVisible)
        self._select_policy("Explicit Resolution")
        self.assertEqual(self.controls["resolution_x"].value, 77)
        self.assertEqual(self.controls["samples_per_cell"].value, 24)


if __name__ == "__main__":
    unittest.main()
