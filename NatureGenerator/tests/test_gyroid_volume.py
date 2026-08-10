"""Focused tests for the Fusion-independent Gyroid Volume pipeline."""

import math
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

from commands.gyroid_volume import execute_gyroid_volume
from fusion.gyroid_volume import (
    _create_parameter_inputs,
    _read_parameter_values,
    _update_parameter_visibility,
)
from fusion.gyroid_volume_preview import GyroidVolumePreviewController
from fusion import gyroid_volume as volume_runtime
from tests.test_fusion_integration import (
    FakeCommand,
    fake_adsk_modules,
    fake_fusion_ui,
)
from volume import (
    BoundaryMode,
    GeometryMode,
    GyroidVolumeField,
    GyroidVolumeRequest,
    VOLUME_APPLY_MAX_SAMPLES,
    VOLUME_PARAMETER_DEFINITIONS,
    VOLUME_PREVIEW_MAX_SAMPLES,
    VolumeExecutionContext,
    PreviewQuality,
    VolumeSafetyLimitError,
    enforce_volume_sample_limit,
    estimate_volume_size,
    select_volume_resolution,
    generate_gyroid_volume,
    validate_volume_size,
)


def request(**overrides):
    values = {
        "resolution_x": 16,
        "resolution_y": 16,
        "resolution_z": 16,
    }
    values.update(overrides)
    return GyroidVolumeRequest(**values)


class GyroidVolumeFieldTests(unittest.TestCase):
    def test_field_is_deterministic_and_periodic(self):
        field = GyroidVolumeField(20.0, 0.2, -0.4, 0.7)
        point = (3.25, -7.5, 11.75)
        self.assertEqual(field(*point), field(*point))
        self.assertAlmostEqual(
            field(*point),
            field(point[0] + 20.0, point[1], point[2]),
        )
        self.assertAlmostEqual(
            field(*point),
            field(point[0], point[1] - 20.0, point[2]),
        )

    def test_phase_changes_field(self):
        point = (3.0, 5.0, 7.0)
        baseline = GyroidVolumeField(20.0)(*point)
        self.assertNotEqual(
            baseline, GyroidVolumeField(20.0, phase_x=0.8)(*point)
        )
        self.assertNotEqual(
            baseline, GyroidVolumeField(20.0, phase_y=-0.6)(*point)
        )
        self.assertNotEqual(
            baseline, GyroidVolumeField(20.0, phase_z=1.2)(*point)
        )


class GyroidVolumeRequestTests(unittest.TestCase):
    def test_metadata_defaults_ranges_types_and_units(self):
        definitions = {
            item.parameter_id: item
            for item in VOLUME_PARAMETER_DEFINITIONS
        }
        self.assertEqual(len(definitions), 22)
        self.assertEqual(
            definitions["preview_quality"].choices,
            (
                ("draft", "Draft"),
                ("standard", "Standard"),
                ("final", "Final"),
            ),
        )
        self.assertEqual(
            definitions["preview_quality"].default_value, "standard"
        )
        self.assertEqual(
            definitions["tpms_type"].choices,
            (
                ("gyroid", "Gyroid"),
                ("schwarz_p", "Schwarz P"),
                ("diamond", "Diamond"),
                ("neovius", "Neovius"),
            ),
        )
        self.assertEqual(definitions["tpms_type"].default_value, "gyroid")
        self.assertEqual(
            definitions["geometry_mode"].choices,
            (("surface", "Surface"), ("thickened", "Thickened")),
        )
        self.assertEqual(definitions["geometry_mode"].default_value, "surface")
        self.assertEqual(definitions["wall_thickness"].default_value, 1.0)
        self.assertEqual(definitions["wall_thickness"].minimum, 0.1)
        self.assertEqual(definitions["wall_thickness"].maximum, 20.0)
        self.assertEqual(
            definitions["wall_thickness"].visible_when,
            ("geometry_mode", ("thickened",)),
        )
        self.assertEqual(definitions["width"].default_value, 60.0)
        self.assertEqual(
            definitions["domain_mode"].choices,
            (("dimensions", "Dimensions"), ("cell_count", "Cell Count")),
        )
        self.assertEqual(
            definitions["width"].visible_when,
            ("domain_mode", ("dimensions",)),
        )
        self.assertEqual(definitions["cells_x"].default_value, 1)
        self.assertEqual(definitions["cells_x"].minimum, 1)
        self.assertEqual(definitions["cells_x"].maximum, 50)
        self.assertEqual(
            definitions["cells_x"].visible_when,
            ("domain_mode", ("cell_count",)),
        )
        self.assertEqual(definitions["period"].unit, "mm")
        self.assertEqual(definitions["iso_value"].minimum, -1.5)
        self.assertEqual(definitions["resolution_x"].minimum, 8)
        self.assertEqual(definitions["resolution_x"].maximum, 160)
        self.assertEqual(definitions["phase_z"].unit, "rad")
        self.assertEqual(
            definitions["boundary_mode"].choices,
            (("open", "Open"), ("cap", "Cap")),
        )

    def test_request_is_centered_and_validated(self):
        value = GyroidVolumeRequest()
        self.assertEqual(value.minimum, (-30.0, -30.0, -30.0))
        self.assertEqual(value.maximum, (30.0, 30.0, 30.0))
        self.assertEqual(value.resolution, (40, 40, 40))
        self.assertIs(value.boundary_mode, BoundaryMode.OPEN)
        self.assertIs(value.geometry_mode, GeometryMode.SURFACE)
        with self.assertRaisesRegex(ValueError, "Width"):
            GyroidVolumeRequest(width=0.0)
        with self.assertRaisesRegex(ValueError, "Resolution X"):
            GyroidVolumeRequest(resolution_x=7)
        with self.assertRaisesRegex(TypeError, "Resolution X"):
            GyroidVolumeRequest(resolution_x=40.0)


class VolumeSafetyPolicyTests(unittest.TestCase):
    def test_estimate_uses_checked_integer_products(self):
        estimate = estimate_volume_size(40, 50, 60)
        self.assertEqual(estimate.sample_count, 120_000)
        self.assertEqual(estimate.cell_count, 39 * 49 * 59)
        self.assertEqual(estimate.scalar_bytes, 960_000)
        self.assertIsInstance(estimate.sample_count, int)

    def test_preview_limit_accepts_exact_boundary_and_rejects_next(self):
        self.assertEqual(
            enforce_volume_sample_limit(
                750_000, (100, 100, 75),
                VolumeExecutionContext.PREVIEW,
            ),
            VOLUME_PREVIEW_MAX_SAMPLES,
        )
        with self.assertRaisesRegex(
            VolumeSafetyLimitError,
            "750,001 scalar samples.*Preview limit of 750,000",
        ):
            enforce_volume_sample_limit(
                750_001, (100, 100, 76),
                VolumeExecutionContext.PREVIEW,
            )

    def test_apply_limit_accepts_exact_boundary_and_rejects_next(self):
        self.assertEqual(
            enforce_volume_sample_limit(
                2_000_000, (125, 100, 160),
                VolumeExecutionContext.APPLY,
            ),
            VOLUME_APPLY_MAX_SAMPLES,
        )
        with self.assertRaisesRegex(
            VolumeSafetyLimitError,
            "2,000,001 scalar samples.*Apply limit of 2,000,000",
        ):
            enforce_volume_sample_limit(
                2_000_001, (125, 101, 160),
                VolumeExecutionContext.APPLY,
            )

    def test_validation_uses_resolution_product(self):
        self.assertEqual(
            validate_volume_size(
                100, 100, 75, VolumeExecutionContext.PREVIEW
            ).sample_count,
            750_000,
        )
        with self.assertRaises(VolumeSafetyLimitError):
            validate_volume_size(
                100, 100, 76, VolumeExecutionContext.PREVIEW
            )

    def test_oversized_request_is_rejected_before_sampling(self):
        oversized = request(
            resolution_x=100,
            resolution_y=100,
            resolution_z=100,
            execution_context=VolumeExecutionContext.PREVIEW,
            preview_quality=PreviewQuality.FINAL,
        )
        with patch("volume.VoxelGrid.sample") as sample:
            with self.assertRaises(VolumeSafetyLimitError):
                generate_gyroid_volume(oversized)
            sample.assert_not_called()


class GyroidVolumeGeometryTests(unittest.TestCase):
    def test_default_focused_fixture_has_stable_digest(self):
        first = generate_gyroid_volume(request())
        second = generate_gyroid_volume(request())
        self.assertEqual(first.mesh, second.mesh)
        self.assertEqual(
            first.digest,
            "2a762f15dcc93985901ac77d926357ef0b9d0b697137474bd30216c76992a0ba",
        )
        self.assertEqual(first.digest, second.digest)

    def test_iso_resolution_dimensions_and_phases_change_mesh(self):
        baseline = generate_gyroid_volume(request()).digest
        alternatives = (
            request(iso_value=0.35),
            request(resolution_x=17),
            request(width=55.0),
            request(depth=52.0),
            request(height=48.0),
            request(phase_x=0.5),
            request(phase_y=-0.7),
            request(phase_z=0.9),
        )
        for changed in alternatives:
            with self.subTest(changed=changed):
                self.assertNotEqual(
                    generate_gyroid_volume(changed).digest, baseline
                )

    def test_geometry_is_finite_oriented_nondegenerate_and_measured_open(self):
        result = generate_gyroid_volume(request())
        statistics = result.statistics
        self.assertTrue(all(
            math.isfinite(coordinate)
            for vertex in result.mesh.vertices
            for coordinate in vertex
        ))
        self.assertEqual(statistics.degenerate_face_count, 0)
        self.assertEqual(statistics.inconsistent_winding_edge_count, 0)
        self.assertEqual(statistics.nonmanifold_edge_count, 0)
        self.assertGreater(statistics.boundary_edge_count, 0)
        self.assertFalse(statistics.is_watertight)
        self.assertTrue(statistics.is_manifold)
        self.assertEqual(result.boundary_behavior, "open_at_bounds")
        self.assertEqual(
            statistics.bounds,
            ((-30.0, -30.0, -30.0), (30.0, 30.0, 30.0)),
        )
        self.assertGreater(statistics.surface_area, 0.0)


class FakeParameterInputs:
    def __init__(self):
        self.created = {}

    def addValueInput(self, input_id, name, unit, initial):
        value = SimpleNamespace(
            id=input_id, name=name, unit=unit, value=initial.value
        )
        self.created[input_id] = value
        return value

    def addFloatSpinnerCommandInput(
        self, input_id, name, unit, minimum, maximum, step, initial
    ):
        value = SimpleNamespace(
            id=input_id, name=name, unit=unit, value=initial,
            minimumValue=minimum, maximumValue=maximum,
        )
        self.created[input_id] = value
        return value

    def addIntegerSpinnerCommandInput(
        self, input_id, name, minimum, maximum, step, initial
    ):
        return self.addFloatSpinnerCommandInput(
            input_id, name, "", minimum, maximum, step, initial
        )

    def addDropDownCommandInput(self, input_id, name, style):
        control = SimpleNamespace(
            id=input_id, name=name, selectedItem=None
        )
        items = []

        def add(display_name, selected, icon):
            item = SimpleNamespace(name=display_name)
            items.append(item)
            if selected:
                control.selectedItem = item
            return item

        control.listItems = SimpleNamespace(add=add, items=items)
        self.created[input_id] = control
        return control

    def addTextBoxCommandInput(
        self, input_id, name, text, rows, is_read_only
    ):
        control = SimpleNamespace(
            id=input_id,
            name=name,
            text=text,
            numRows=rows,
            isReadOnly=is_read_only,
        )
        self.created[input_id] = control
        return control


class VolumeFusionBoundaryTests(unittest.TestCase):
    @staticmethod
    def _active_domain_control(command, parameter_id):
        prefix = "gyroidVolume_{}_".format(parameter_id)
        matches = [
            control for input_id, control in command.commandInputs.items.items()
            if input_id.startswith(prefix)
        ]
        if len(matches) != 1:
            raise AssertionError(
                "expected one active {} control, found {}".format(
                    parameter_id, len(matches)
                )
            )
        return matches[0]

    def test_cell_count_live_values_drive_diagnostics_preview_and_apply(self):
        import importlib

        from commands.gyroid_volume import execute_tpms_volume

        volume_builder_runtime = importlib.import_module(
            "fusion.volume_mesh_builder"
        )
        app, ui, _, _ = fake_fusion_ui()
        requests = []

        class LaggingEventControl:
            """Expose the event value once, then stale semantic readback."""

            def __init__(self, input_id, event_value, stale_value):
                self.id = input_id
                self._event_value = event_value
                self._readback = stale_value
                self._reads = 0
                self.visibleValue = event_value

            @property
            def value(self):
                self._reads += 1
                return (
                    self._event_value
                    if self._reads == 1
                    else self._readback
                )

            def commit(self):
                self._readback = self._event_value

        def execute(request_value, *args, **kwargs):
            requests.append(request_value)
            return execute_tpms_volume(request_value, *args, **kwargs)

        def build(mesh, name):
            created = SimpleNamespace(
                name=name, isValid=True, deleted=False, mesh=mesh
            )
            created.deleteMe = lambda: (
                setattr(created, "deleted", True),
                setattr(created, "isValid", False),
            )
            return created

        volume_runtime._started = False
        volume_runtime._handlers.clear()
        volume_runtime._command_handler_groups.clear()
        volume_runtime._preview_controllers.clear()
        with patch.dict(sys.modules, fake_adsk_modules(app)):
            with patch(
                "commands.gyroid_volume.execute_tpms_volume",
                side_effect=execute,
            ):
                with patch.object(
                    volume_builder_runtime.VolumeMeshBuilder,
                    "build",
                    side_effect=build,
                ):
                    volume_runtime.start()
                    definition = ui.commandDefinitions.itemById(
                        volume_runtime.COMMAND_ID
                    )
                    command = FakeCommand()
                    definition.commandCreated.handlers[0].notify(
                        SimpleNamespace(command=command)
                    )
                    auto = command.commandInputs.items[
                        volume_runtime.AUTO_PREVIEW_INPUT_ID
                    ]
                    auto.value = False
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=auto)
                    )
                    domain_mode = command.commandInputs.items[
                        volume_runtime._parameter_input_id("domain_mode")
                    ]
                    domain_mode.selectedItem = next(
                        item for item in domain_mode.listItems.items
                        if item.name == "Cell Count"
                    )
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=domain_mode)
                    )
                    lagging_controls = []
                    for parameter_id, value in (
                        ("cells_x", 4), ("cells_y", 2), ("cells_z", 1)
                    ):
                        control = self._active_domain_control(
                            command, parameter_id
                        )
                        event_control = LaggingEventControl(
                            control.id, value, control.value
                        )
                        lagging_controls.append(
                            (parameter_id, event_control, control)
                        )
                        command.inputChanged.handlers[0].notify(
                            SimpleNamespace(input=event_control)
                        )
                    changed_handler = command.inputChanged.handlers[0]
                    self.assertEqual(
                        changed_handler.bank_state.cell_counts,
                        {"cells_x": 4, "cells_y": 2, "cells_z": 1},
                    )
                    self.assertEqual(
                        changed_handler.coordinator.pending.request
                        .resolved_dimensions,
                        (80.0, 40.0, 20.0),
                    )
                    self.assertEqual(
                        command.commandInputs.items[
                            volume_runtime._domain_diagnostic_input_id(
                                "calculated_width"
                            )
                        ].text,
                        "80 mm",
                    )
                    for axis, expected in (
                        ("x", "80 mm"), ("y", "40 mm"), ("z", "20 mm")
                    ):
                        self.assertEqual(
                            command.commandInputs.items[
                                volume_runtime._domain_diagnostic_input_id(
                                    "calculated_{}".format(
                                        {"x": "width", "y": "depth", "z": "height"}[axis]
                                    )
                                )
                            ].text,
                            expected,
                        )
                    for parameter_id, event_control, live_control in (
                        lagging_controls
                    ):
                        event_control.commit()
                        live_control.value = event_control.value
                        live_control.visibleValue = event_control.value
                        changed_handler.parameter_inputs[
                            parameter_id
                        ] = live_control

                    domain_mode.selectedItem = next(
                        item for item in domain_mode.listItems.items
                        if item.name == "Dimensions"
                    )
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=domain_mode)
                    )
                    dimension_events = []
                    for parameter_id, value in (
                        ("width", 8.0), ("depth", 4.0), ("height", 2.0)
                    ):
                        control = self._active_domain_control(
                            command, parameter_id
                        )
                        event_control = LaggingEventControl(
                            control.id, value, control.value
                        )
                        dimension_events.append(
                            (parameter_id, event_control, control)
                        )
                        command.inputChanged.handlers[0].notify(
                            SimpleNamespace(input=event_control)
                        )
                    self.assertEqual(
                        changed_handler.bank_state.dimensions,
                        {"width": 8.0, "depth": 4.0, "height": 2.0},
                    )
                    self.assertEqual(
                        changed_handler.coordinator.pending.request
                        .resolved_dimensions,
                        (80.0, 40.0, 20.0),
                    )
                    for axis, expected in (("x", "4"), ("y", "2"), ("z", "1")):
                        self.assertEqual(
                            command.commandInputs.items[
                                volume_runtime._domain_diagnostic_input_id(
                                    "effective_cells_{}".format(axis)
                                )
                            ].text,
                            expected,
                        )
                    for parameter_id, event_control, live_control in (
                        dimension_events
                    ):
                        event_control.commit()
                        live_control.value = event_control.value
                        live_control.visibleValue = event_control.value
                        changed_handler.parameter_inputs[
                            parameter_id
                        ] = live_control

                    target = {
                        "width": 6.5,
                        "depth": 4.0,
                        "height": 2.5,
                    }
                    expected_effective = {
                        "x": "3.25", "y": "2", "z": "1.25"
                    }
                    orders = (
                        ("depth", "height", "width"),
                        ("width", "height", "depth"),
                        ("width", "depth", "height"),
                    )
                    for order in orders:
                        for parameter_id in order[:-1]:
                            control = self._active_domain_control(
                                command, parameter_id
                            )
                            control.value = target[parameter_id]
                            control.visibleValue = target[parameter_id]
                            command.inputChanged.handlers[0].notify(
                                SimpleNamespace(input=control)
                            )
                        last_parameter = order[-1]
                        live_control = self._active_domain_control(
                            command, last_parameter
                        )
                        last_event = LaggingEventControl(
                            live_control.id,
                            target[last_parameter],
                            live_control.value,
                        )
                        command.inputChanged.handlers[0].notify(
                            SimpleNamespace(input=last_event)
                        )
                        self.assertEqual(
                            changed_handler.bank_state.dimensions,
                            target,
                        )
                        self.assertEqual(
                            {
                                item: changed_handler.parameter_inputs[
                                    item
                                ].visibleValue
                                for item in (
                                    "width", "depth", "height"
                                )
                            },
                            target,
                        )
                        current_request = (
                            changed_handler.coordinator.pending.request
                        )
                        self.assertEqual(
                            current_request.resolved_dimensions,
                            (65.0, 40.0, 25.0),
                        )
                        self.assertEqual(
                            current_request.domain.effective_cell_counts,
                            (3.25, 2.0, 1.25),
                        )
                        for axis, expected in expected_effective.items():
                            self.assertEqual(
                                command.commandInputs.items[
                                    volume_runtime._domain_diagnostic_input_id(
                                        "effective_cells_{}".format(axis)
                                    )
                                ].text,
                                expected,
                            )
                        last_event.commit()
                        live_control.value = last_event.value
                        live_control.visibleValue = last_event.value
                        changed_handler.parameter_inputs[
                            last_parameter
                        ] = live_control

                    bank_before_policy = changed_handler.bank_state.values
                    policy = command.commandInputs.items[
                        volume_runtime._parameter_input_id(
                            "resolution_policy"
                        )
                    ]
                    policy.selectedItem = next(
                        item for item in policy.listItems.items
                        if item.name == "Samples per Cell"
                    )
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=policy)
                    )
                    self.assertEqual(
                        changed_handler.bank_state.values,
                        bank_before_policy,
                    )
                    self.assertEqual(
                        changed_handler.coordinator.pending.request
                        .resolved_dimensions,
                        (65.0, 40.0, 25.0),
                    )
                    for axis in ("x", "y", "z"):
                        command.commandInputs.items[
                            volume_runtime._parameter_input_id(
                                "resolution_{}".format(axis)
                            )
                        ].value = 8
                    preview = command.commandInputs.items[
                        volume_runtime.PREVIEW_INPUT_ID
                    ]
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=preview)
                    )
                    command.executePreview.handlers[0].notify(
                        SimpleNamespace(isValidResult=None)
                    )
                    command.execute.handlers[0].notify(SimpleNamespace())
                    self.assertEqual(len(requests), 2)
                    self.assertEqual(
                        [item.resolved_dimensions for item in requests],
                        [(65.0, 40.0, 25.0), (65.0, 40.0, 25.0)],
                    )
                    volume_runtime.stop()

    def test_z_flat_domain_replacement_preserves_complete_command_lifecycle(self):
        app, ui, _, _ = fake_fusion_ui()
        bodies = []
        requests = []

        def execute(request, build, name, record_insertion):
            requests.append(request)
            body = SimpleNamespace(
                name=name, isValid=True, deleted=False
            )

            def delete():
                body.deleted = True
                body.isValid = False

            body.deleteMe = delete
            bodies.append(body)
            record_insertion(0.0)
            return SimpleNamespace(mesh=object(), digest="fixture"), body

        volume_runtime._started = False
        volume_runtime._handlers.clear()
        volume_runtime._command_handler_groups.clear()
        volume_runtime._preview_controllers.clear()
        with patch.dict(sys.modules, fake_adsk_modules(app)):
            with patch(
                "commands.gyroid_volume.execute_tpms_volume",
                side_effect=execute,
            ):
                volume_runtime.start()
                definition = ui.commandDefinitions.itemById(
                    volume_runtime.COMMAND_ID
                )
                command = FakeCommand()
                definition.commandCreated.handlers[0].notify(
                    SimpleNamespace(command=command)
                )

                required_ids = {
                    volume_runtime.PREVIEW_INPUT_ID,
                    volume_runtime.AUTO_PREVIEW_INPUT_ID,
                    volume_runtime.PREVIEW_STATUS_INPUT_ID,
                    volume_runtime._group_input_id("quality"),
                    volume_runtime._group_input_id("advanced"),
                }
                self.assertTrue(
                    required_ids.issubset(command.commandInputs.items)
                )
                self.assertTrue(command.commandInputs.items[
                    volume_runtime.AUTO_PREVIEW_INPUT_ID
                ].value)

                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 1)
                self.assertFalse(bodies[0].deleted)

                for parameter_id, value in (
                    ("width", 6.5), ("depth", 4.0), ("height", 2.5)
                ):
                    control = self._active_domain_control(
                        command, parameter_id
                    )
                    control.value = value
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=control)
                    )

                domain_mode = command.commandInputs.items[
                    volume_runtime._parameter_input_id("domain_mode")
                ]

                def switch(label):
                    domain_mode.selectedItem = next(
                        item for item in domain_mode.listItems.items
                        if item.name == label
                    )
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=domain_mode)
                    )

                stale_width = self._active_domain_control(command, "width")
                switch("Cell Count")
                self.assertTrue(stale_width.deleted)
                for parameter_id in ("width", "depth", "height"):
                    with self.assertRaises(AssertionError):
                        self._active_domain_control(command, parameter_id)
                for parameter_id, value in (
                    ("cells_x", 3), ("cells_y", 2), ("cells_z", 1)
                ):
                    control = self._active_domain_control(
                        command, parameter_id
                    )
                    control.value = value
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=control)
                    )
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=stale_width)
                )
                self.assertEqual(
                    tuple(
                        self._active_domain_control(command, item).value
                        for item in ("cells_x", "cells_y", "cells_z")
                    ),
                    (3, 2, 1),
                )

                for _ in range(10):
                    switch("Dimensions")
                    self.assertEqual(
                        tuple(
                            self._active_domain_control(command, item).value
                            for item in ("width", "depth", "height")
                        ),
                        (6.5, 4.0, 2.5),
                    )
                    switch("Cell Count")
                    self.assertEqual(
                        tuple(
                            self._active_domain_control(command, item).value
                            for item in ("cells_x", "cells_y", "cells_z")
                        ),
                        (3, 2, 1),
                    )

                switch("Dimensions")
                for parameter_id, value in (
                    ("width", 8.0), ("depth", 4.5), ("height", 3.0)
                ):
                    control = self._active_domain_control(
                        command, parameter_id
                    )
                    control.value = value
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=control)
                    )
                switch("Cell Count")
                for parameter_id, value in (
                    ("cells_x", 4), ("cells_y", 3), ("cells_z", 2)
                ):
                    control = self._active_domain_control(
                        command, parameter_id
                    )
                    control.value = value
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=control)
                    )
                switch("Dimensions")
                self.assertEqual(
                    tuple(
                        self._active_domain_control(command, item).value
                        for item in ("width", "depth", "height")
                    ),
                    (8.0, 4.5, 3.0),
                )
                switch("Cell Count")
                self.assertEqual(
                    tuple(
                        self._active_domain_control(command, item).value
                        for item in ("cells_x", "cells_y", "cells_z")
                    ),
                    (4, 3, 2),
                )
                self.assertTrue(
                    required_ids.issubset(command.commandInputs.items)
                )

                resolution_policy = command.commandInputs.items[
                    volume_runtime._parameter_input_id("resolution_policy")
                ]
                resolution_policy.selectedItem = next(
                    item for item in resolution_policy.listItems.items
                    if item.name == "Samples per Cell"
                )
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=resolution_policy)
                )
                samples_per_cell = command.commandInputs.items[
                    volume_runtime._parameter_input_id("samples_per_cell")
                ]
                self.assertTrue(samples_per_cell.isVisible)
                samples_per_cell.value = 4
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=samples_per_cell)
                )

                auto = command.commandInputs.items[
                    volume_runtime.AUTO_PREVIEW_INPUT_ID
                ]
                auto.value = False
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=auto)
                )
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 1)
                preview = command.commandInputs.items[
                    volume_runtime.PREVIEW_INPUT_ID
                ]
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=preview)
                )
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 2)
                self.assertEqual(
                    sum(body.isValid for body in bodies), 1
                )

                command.execute.handlers[0].notify(SimpleNamespace())
                self.assertEqual(len(bodies), 3)
                self.assertEqual(
                    sum(body.isValid for body in bodies), 1
                )
                self.assertFalse(bodies[2].deleted)
                self.assertFalse(bodies[2].name.startswith(
                    "NatureGenerator Preview"
                ))
                self.assertEqual(
                    select_volume_resolution(requests[-2]).final_resolution,
                    (17, 13, 9),
                )
                self.assertEqual(
                    select_volume_resolution(requests[-1]).effective_resolution,
                    (17, 13, 9),
                )
                command.destroy.handlers[0].notify(SimpleNamespace())

    def test_metadata_drives_all_ui_parameters(self):
        inputs = FakeParameterInputs()
        adsk_core = SimpleNamespace(
            DropDownStyles=SimpleNamespace(
                TextListDropDownStyle="text-list"
            ),
            ValueInput=SimpleNamespace(
                createByString=lambda expression: SimpleNamespace(
                    value=float(expression.split()[0]) / 10.0
                )
            )
        )
        controls = _create_parameter_inputs(
            inputs, adsk_core, VOLUME_PARAMETER_DEFINITIONS
        )
        self.assertEqual(
            tuple(controls),
            tuple(
                definition.parameter_id
                for definition in VOLUME_PARAMETER_DEFINITIONS
            ),
        )
        values = _read_parameter_values(
            controls, VOLUME_PARAMETER_DEFINITIONS
        )
        _update_parameter_visibility(
            controls, VOLUME_PARAMETER_DEFINITIONS
        )
        self.assertFalse(controls["wall_thickness"].isVisible)
        controls["geometry_mode"].selectedItem = next(
            item for item in controls["geometry_mode"].listItems.items
            if item.name == "Thickened"
        )
        _update_parameter_visibility(
            controls, VOLUME_PARAMETER_DEFINITIONS
        )
        self.assertTrue(controls["wall_thickness"].isVisible)
        self.assertEqual(controls["wall_thickness"].value, 0.1)
        self.assertEqual(values["width"], 60.0)
        self.assertEqual(values["resolution_z"], 40)
        self.assertEqual(values["phase_x"], 0.0)
        self.assertEqual(values["boundary_mode"], "open")
        self.assertEqual(values["geometry_mode"], "surface")
        self.assertEqual(values["preview_quality"], "standard")

    def test_apply_inserts_exactly_one_final_mesh(self):
        inserted = []
        sentinel = object()
        result, body = execute_gyroid_volume(
            request(),
            lambda mesh, name: inserted.append((mesh, name)) or sentinel,
            "NatureGenerator — Gyroid Volume",
        )
        self.assertIs(body, sentinel)
        self.assertEqual(
            inserted, [(result.mesh, "NatureGenerator — Gyroid Volume")]
        )

    def test_preview_replacement_cancel_and_stop_cleanup_are_owned(self):
        controller = GyroidVolumePreviewController()
        first = SimpleNamespace(isValid=True, deleted=False)
        first.deleteMe = lambda: setattr(first, "deleted", True)
        second = SimpleNamespace(isValid=True, deleted=False)
        second.deleteMe = lambda: setattr(second, "deleted", True)
        unrelated = SimpleNamespace(isValid=True, deleted=False)

        controller.replace(lambda: first)
        controller.replace(lambda: second)
        self.assertTrue(first.deleted)
        self.assertFalse(unrelated.deleted)
        controller.cleanup()
        self.assertTrue(second.deleted)
        self.assertFalse(unrelated.deleted)

    def test_oversized_preview_rejection_leaves_no_stale_preview(self):
        controller = GyroidVolumePreviewController()
        previous = SimpleNamespace(isValid=True, deleted=False)
        previous.deleteMe = lambda: setattr(previous, "deleted", True)
        controller.replace(lambda: previous)

        def reject():
            enforce_volume_sample_limit(
                750_001,
                (100, 100, 76),
                VolumeExecutionContext.PREVIEW,
            )

        with self.assertRaises(VolumeSafetyLimitError):
            controller.replace(reject)
        self.assertTrue(previous.deleted)
        self.assertIsNone(controller.body)

    def test_independent_command_preview_apply_cancel_and_stop_lifecycle(self):
        app, ui, _, _ = fake_fusion_ui()
        bodies = []

        def build(mesh, name):
            body = SimpleNamespace(
                name=name, isValid=True, deleted=False, mesh=mesh
            )
            body.deleteMe = lambda: (
                setattr(body, "deleted", True),
                setattr(body, "isValid", False),
            )
            bodies.append(body)
            return body

        volume_runtime._started = False
        volume_runtime._handlers.clear()
        volume_runtime._command_handler_groups.clear()
        volume_runtime._preview_controllers.clear()
        with patch.dict(sys.modules, fake_adsk_modules(app)):
            with patch(
                "fusion.volume_mesh_builder.VolumeMeshBuilder.build",
                side_effect=build,
            ):
                volume_runtime.start()
                definition = ui.commandDefinitions.itemById(
                    volume_runtime.COMMAND_ID
                )
                command = FakeCommand()
                definition.commandCreated.handlers[0].notify(
                    SimpleNamespace(command=command)
                )
                for axis in ("x", "y", "z"):
                    command.commandInputs.items[
                        volume_runtime._parameter_input_id(
                            "resolution_{}".format(axis)
                        )
                    ].value = 8

                preview_input = command.commandInputs.items[
                    volume_runtime.PREVIEW_INPUT_ID
                ]
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=preview_input)
                )
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 1)
                self.assertFalse(bodies[0].deleted)
                self.assertTrue(
                    command.commandInputs.items[
                        volume_runtime.AUTO_PREVIEW_INPUT_ID
                    ].value
                )
                self.assertEqual(
                    [
                        command.commandInputs.items[
                            volume_runtime._group_input_id(group_id)
                        ].isExpanded
                        for group_id in (
                            "geometry",
                            "domain",
                            "quality",
                            "advanced",
                        )
                    ],
                    [True, True, False, False],
                )

                diagnostic = command.commandInputs.items[
                    volume_runtime._domain_diagnostic_input_id(
                        "effective_cells_x"
                    )
                ]
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=diagnostic)
                )
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 1)

                width = self._active_domain_control(command, "width")
                width.value = 0.0
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=width)
                )
                self.assertFalse(bodies[0].deleted)
                self.assertEqual(ui.messages, [])
                self.assertIn(
                    "invalid input",
                    command.commandInputs.items[
                        volume_runtime.PREVIEW_STATUS_INPUT_ID
                    ].text,
                )
                width.value = 6.0
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=width)
                )
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 1)
                self.assertFalse(bodies[0].deleted)

                tpms_type = command.commandInputs.items[
                    volume_runtime._parameter_input_id("tpms_type")
                ]
                tpms_type.selectedItem = next(
                    item for item in tpms_type.listItems.items
                    if item.name == "Schwarz P"
                )
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=tpms_type)
                )
                self.assertFalse(bodies[0].deleted)
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertTrue(bodies[0].deleted)
                self.assertFalse(bodies[1].deleted)

                preview_quality = command.commandInputs.items[
                    volume_runtime._parameter_input_id("preview_quality")
                ]
                preview_quality.selectedItem = next(
                    item for item in preview_quality.listItems.items
                    if item.name == "Draft"
                )
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=preview_quality)
                )
                self.assertFalse(bodies[1].deleted)
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertFalse(bodies[1].deleted)
                self.assertEqual(len(bodies), 2)

                phase_values = {
                    "phase_x": 0.31,
                    "phase_y": -0.17,
                    "phase_z": 0.23,
                }
                for parameter_id, value in phase_values.items():
                    command.commandInputs.items[
                        volume_runtime._parameter_input_id(parameter_id)
                    ].value = value
                boundary_mode = command.commandInputs.items[
                    volume_runtime._parameter_input_id("boundary_mode")
                ]
                boundary_mode.selectedItem = next(
                    item for item in boundary_mode.listItems.items
                    if item.name == "Cap"
                )
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=boundary_mode)
                )
                self.assertFalse(bodies[1].deleted)
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 3)
                self.assertTrue(bodies[1].deleted)
                self.assertTrue(bodies[2].mesh.statistics().is_watertight)

                geometry_mode = command.commandInputs.items[
                    volume_runtime._parameter_input_id("geometry_mode")
                ]
                wall_thickness = command.commandInputs.items[
                    volume_runtime._parameter_input_id("wall_thickness")
                ]
                geometry_mode.selectedItem = next(
                    item for item in geometry_mode.listItems.items
                    if item.name == "Thickened"
                )
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=geometry_mode)
                )
                self.assertFalse(bodies[2].deleted)
                self.assertTrue(wall_thickness.isVisible)
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 4)
                self.assertTrue(bodies[2].deleted)
                self.assertTrue(bodies[3].mesh.statistics().is_watertight)

                wall_thickness.value = 0.15
                command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=wall_thickness)
                )
                self.assertFalse(bodies[3].deleted)
                command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                self.assertEqual(len(bodies), 5)
                self.assertTrue(bodies[3].deleted)
                self.assertTrue(bodies[4].mesh.statistics().is_watertight)

                command.execute.handlers[0].notify(SimpleNamespace())
                self.assertTrue(bodies[4].deleted)
                self.assertEqual(len(bodies), 6)
                self.assertEqual(
                    bodies[5].name, "NatureGenerator — TPMS — Schwarz P"
                )

                command.destroy.handlers[0].notify(SimpleNamespace())
                self.assertFalse(bodies[5].deleted)

                second_command = FakeCommand()
                definition.commandCreated.handlers[0].notify(
                    SimpleNamespace(command=second_command)
                )
                for axis in ("x", "y", "z"):
                    second_command.commandInputs.items[
                        volume_runtime._parameter_input_id(
                            "resolution_{}".format(axis)
                        )
                    ].value = 8
                second_preview = second_command.commandInputs.items[
                    volume_runtime.PREVIEW_INPUT_ID
                ]
                second_command.inputChanged.handlers[0].notify(
                    SimpleNamespace(input=second_preview)
                )
                second_command.executePreview.handlers[0].notify(
                    SimpleNamespace(isValidResult=None)
                )
                stop_owned = bodies[-1]
                volume_runtime.stop()
                self.assertTrue(stop_owned.deleted)

    def test_policy_and_display_only_group_events_restore_cached_preview(self):
        import importlib

        from commands.gyroid_volume import execute_tpms_volume

        volume_builder_runtime = importlib.import_module(
            "fusion.volume_mesh_builder"
        )

        app, ui, _, _ = fake_fusion_ui()
        bodies = []

        def build(mesh, name):
            created = SimpleNamespace(
                name=name, isValid=True, deleted=False, mesh=mesh
            )

            def delete():
                created.deleted = True
                created.isValid = False

            created.deleteMe = delete
            bodies.append(created)
            return created

        volume_runtime._started = False
        volume_runtime._handlers.clear()
        volume_runtime._command_handler_groups.clear()
        volume_runtime._preview_controllers.clear()
        with patch.dict(sys.modules, fake_adsk_modules(app)):
            with patch(
                "commands.gyroid_volume.execute_tpms_volume",
                wraps=execute_tpms_volume,
            ) as generate:
                with patch.object(
                    volume_builder_runtime.VolumeMeshBuilder,
                    "build",
                    side_effect=build,
                ):
                    volume_runtime.start()
                    definition = ui.commandDefinitions.itemById(
                        volume_runtime.COMMAND_ID
                    )
                    command = FakeCommand()
                    definition.commandCreated.handlers[0].notify(
                        SimpleNamespace(command=command)
                    )
                    for axis in ("x", "y", "z"):
                        command.commandInputs.items[
                            volume_runtime._parameter_input_id(
                                "resolution_{}".format(axis)
                            )
                        ].value = 8

                    preview_input = command.commandInputs.items[
                        volume_runtime.PREVIEW_INPUT_ID
                    ]
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=preview_input)
                    )
                    command.executePreview.handlers[0].notify(
                        SimpleNamespace(isValidResult=None)
                    )
                    self.assertEqual(generate.call_count, 1)

                    auto = command.commandInputs.items[
                        volume_runtime.AUTO_PREVIEW_INPUT_ID
                    ]
                    auto.value = False
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=auto)
                    )
                    bodies[-1].isValid = False
                    command.executePreview.handlers[0].notify(
                        SimpleNamespace(isValidResult=None)
                    )
                    self.assertEqual(generate.call_count, 1)
                    self.assertEqual(len(bodies), 2)
                    self.assertTrue(bodies[-1].isValid)

                    for auto_enabled in (False, True):
                        auto.value = auto_enabled
                        command.inputChanged.handlers[0].notify(
                            SimpleNamespace(input=auto)
                        )
                        for group_id in (
                            "geometry", "domain", "quality", "advanced"
                        ):
                            group = command.commandInputs.items[
                                volume_runtime._group_input_id(group_id)
                            ]
                            group.isExpanded = not group.isExpanded
                            command.inputChanged.handlers[0].notify(
                                SimpleNamespace(input=group)
                            )
                            bodies[-1].isValid = False
                            command.executePreview.handlers[0].notify(
                                SimpleNamespace(isValidResult=None)
                            )
                            self.assertEqual(generate.call_count, 1)
                            self.assertTrue(bodies[-1].isValid)
                            self.assertEqual(
                                volume_runtime._preview_controllers[
                                    0
                                ].owned_body_count,
                                1,
                            )
                    self.assertEqual(len(bodies), 10)
                    auto.value = False
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=auto)
                    )

                    phase_x = command.commandInputs.items[
                        volume_runtime._parameter_input_id("phase_x")
                    ]
                    phase_x.value = 0.25
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=phase_x)
                    )
                    self.assertIn(
                        "outdated",
                        command.commandInputs.items[
                            volume_runtime.PREVIEW_STATUS_INPUT_ID
                        ].text,
                    )
                    command.executePreview.handlers[0].notify(
                        SimpleNamespace(isValidResult=None)
                    )
                    self.assertEqual(generate.call_count, 1)
                    command.inputChanged.handlers[0].notify(
                        SimpleNamespace(input=preview_input)
                    )
                    command.executePreview.handlers[0].notify(
                        SimpleNamespace(isValidResult=None)
                    )
                    self.assertEqual(generate.call_count, 2)
                    self.assertTrue(bodies[-2].deleted)
                    self.assertTrue(bodies[-1].isValid)
                    volume_runtime.stop()
                    self.assertTrue(bodies[-1].deleted)
