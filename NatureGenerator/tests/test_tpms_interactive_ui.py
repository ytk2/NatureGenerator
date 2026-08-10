"""Focused Sprint 40 tests for TPMS Preview identity and lifecycle."""

import json
from types import SimpleNamespace
import unittest

from fusion.gyroid_volume import (
    _GROUP_DEFINITIONS,
    _create_domain_bank_controls,
    _create_grouped_parameter_inputs,
    _create_parameter_inputs,
    _domain_bank_control_id,
    _group_input_id,
    _replace_active_domain_bank,
    _update_parameter_visibility,
)
from fusion.gyroid_volume_preview import GyroidVolumePreviewController
from fusion.tpms_preview_coordinator import TPMSPreviewCoordinator
from fusion.tpms_ui_state import (
    TPMSInputEventKind,
    TPMSParameterBankState,
    classify_tpms_input_event,
)
from fusion.tpms_ui_trace import TRACE_PREFIX, TPMSUITracer
from tests.test_fusion_integration import (
    FakeCommandInputs,
)
from volume import (
    DomainMode,
    GeometryMode,
    GyroidVolumeRequest,
    PreviewQuality,
    VOLUME_PARAMETER_DEFINITIONS,
    VolumeExecutionContext,
    preview_request_identity,
)


def preview_request(**overrides):
    values = {
        "execution_context": VolumeExecutionContext.PREVIEW,
        "resolution_x": 40,
        "resolution_y": 44,
        "resolution_z": 48,
    }
    values.update(overrides)
    return GyroidVolumeRequest(**values)


def body(valid=True):
    result = SimpleNamespace(isValid=valid, deleted=False)

    def delete():
        result.deleted = True
        result.isValid = False

    result.deleteMe = delete
    return result


class PreviewIdentityTests(unittest.TestCase):
    def test_equivalent_domain_modes_have_one_effective_identity(self):
        dimensions = preview_request(
            domain_mode=DomainMode.DIMENSIONS,
            width=60.0,
            depth=40.0,
            height=20.0,
            cells_x=29,
            cells_y=31,
            cells_z=37,
            period=20.0,
        )
        cell_count = preview_request(
            domain_mode=DomainMode.CELL_COUNT,
            width=111.0,
            depth=222.0,
            height=333.0,
            cells_x=3,
            cells_y=2,
            cells_z=1,
            period=20.0,
        )
        self.assertEqual(
            preview_request_identity(dimensions),
            preview_request_identity(cell_count),
        )

    def test_surface_identity_ignores_inactive_wall_thickness(self):
        first = preview_request(wall_thickness=0.1)
        second = preview_request(wall_thickness=19.9)
        self.assertEqual(
            preview_request_identity(first),
            preview_request_identity(second),
        )

    def test_thickened_identity_includes_wall_thickness(self):
        first = preview_request(
            geometry_mode=GeometryMode.THICKENED, wall_thickness=1.0
        )
        second = preview_request(
            geometry_mode=GeometryMode.THICKENED, wall_thickness=2.0
        )
        self.assertNotEqual(
            preview_request_identity(first),
            preview_request_identity(second),
        )

    def test_identity_uses_effective_not_nominal_preview_resolution(self):
        draft = preview_request(
            preview_quality=PreviewQuality.DRAFT,
            resolution_x=40,
            resolution_y=40,
            resolution_z=40,
        )
        final = preview_request(
            preview_quality=PreviewQuality.FINAL,
            resolution_x=20,
            resolution_y=20,
            resolution_z=20,
        )
        self.assertEqual(
            preview_request_identity(draft),
            preview_request_identity(final),
        )


class PreviewCoordinatorTests(unittest.TestCase):
    def test_auto_preview_is_enabled_and_manual_mode_is_supported(self):
        coordinator = TPMSPreviewCoordinator()
        request = preview_request()
        self.assertTrue(coordinator.request(request))
        active = coordinator.begin()
        self.assertIsNotNone(active)
        coordinator.complete(active)

    def test_reenable_without_effective_change_does_not_generate(self):
        coordinator = TPMSPreviewCoordinator()
        request = preview_request()
        coordinator.request(request)
        active = coordinator.begin()
        coordinator.complete(active)
        coordinator.set_auto_preview(False)
        self.assertFalse(coordinator.request(request))
        self.assertFalse(coordinator.set_auto_preview(True))
        self.assertIsNone(coordinator.begin())
        self.assertEqual(coordinator.generation_count, 1)

    def test_reenable_consumes_one_newest_pending_request(self):
        coordinator = TPMSPreviewCoordinator()
        coordinator.set_auto_preview(False)
        coordinator.request(preview_request(phase_x=0.1))
        newest = preview_request(phase_x=0.2)
        coordinator.request(newest)
        self.assertTrue(coordinator.set_auto_preview(True))
        active = coordinator.begin()
        self.assertEqual(active.request, newest)
        coordinator.complete(active)
        self.assertEqual(coordinator.generation_count, 1)

        coordinator.set_auto_preview(False)
        changed = preview_request(phase_x=0.5)
        self.assertFalse(coordinator.request(changed))
        self.assertIsNone(coordinator.begin())
        self.assertTrue(coordinator.request(changed, manual=True))
        active = coordinator.begin()
        coordinator.complete(active)
        self.assertEqual(coordinator.current_identity, active.identity)

    def test_rapid_changes_coalesce_to_latest_request(self):
        coordinator = TPMSPreviewCoordinator()
        first = preview_request(phase_x=0.1)
        second = preview_request(phase_x=0.2)
        coordinator.request(first)
        coordinator.request(second)
        active = coordinator.begin()
        self.assertEqual(active.request, second)
        coordinator.complete(active)
        self.assertEqual(coordinator.counters, (2, 1, 0))

    def test_identical_requests_skip_and_return_to_current_cancels_pending(self):
        coordinator = TPMSPreviewCoordinator()
        current = preview_request(phase_x=0.1)
        coordinator.request(current)
        active = coordinator.begin()
        coordinator.complete(active)
        self.assertFalse(coordinator.request(current))
        coordinator.request(preview_request(phase_x=0.2))
        self.assertFalse(coordinator.request(current))
        self.assertIsNone(coordinator.pending)
        self.assertFalse(coordinator.outdated)
        self.assertGreaterEqual(coordinator.identical_skip_count, 2)

    def test_invalid_and_failure_state_recover(self):
        coordinator = TPMSPreviewCoordinator()
        coordinator.mark_invalid("bad dimension")
        self.assertIn("invalid input", coordinator.status)
        request = preview_request()
        coordinator.request(request)
        active = coordinator.begin()
        coordinator.fail(active, RuntimeError("insertion"))
        self.assertIn("previous valid Preview retained", coordinator.status)
        self.assertTrue(coordinator.request(request, manual=True))
        active = coordinator.begin()
        coordinator.complete(active)
        self.assertEqual(coordinator.status, "Preview updated")

    def test_reentrant_begin_is_rejected(self):
        coordinator = TPMSPreviewCoordinator()
        coordinator.request(preview_request())
        active = coordinator.begin()
        self.assertIsNone(coordinator.begin())
        self.assertEqual(coordinator.reentrant_skip_count, 1)
        coordinator.complete(active)


class TransactionalPreviewTests(unittest.TestCase):
    def test_success_promotes_candidate_then_deletes_previous(self):
        controller = GyroidVolumePreviewController()
        previous = body()
        replacement = body()
        controller.replace_transactionally(lambda: previous)
        controller.replace_transactionally(lambda: replacement)
        self.assertTrue(previous.deleted)
        self.assertIs(controller.body, replacement)
        self.assertFalse(replacement.deleted)
        self.assertEqual(controller.maximum_owned_body_count, 2)

    def test_failure_retains_previous(self):
        controller = GyroidVolumePreviewController()
        previous = body()
        controller.replace_transactionally(lambda: previous)

        def fail():
            raise RuntimeError("failed after insertion")

        with self.assertRaises(RuntimeError):
            controller.replace_transactionally(fail)
        self.assertIs(controller.body, previous)
        self.assertFalse(previous.deleted)

    def test_invalid_candidate_is_deleted_and_previous_is_retained(self):
        controller = GyroidVolumePreviewController()
        previous = body()
        invalid = body(valid=False)
        controller.replace_transactionally(lambda: previous)
        with self.assertRaises(RuntimeError):
            controller.replace_transactionally(lambda: invalid)
        self.assertTrue(invalid.deleted)
        self.assertIs(controller.body, previous)

    def test_cleanup_removes_current_and_candidate(self):
        controller = GyroidVolumePreviewController()
        current = body()
        candidate = body()
        controller.replace_transactionally(lambda: current)
        controller._candidate = candidate
        controller.cleanup()
        self.assertTrue(current.deleted)
        self.assertTrue(candidate.deleted)
        self.assertEqual(controller.owned_body_count, 0)

    def test_cached_mesh_restores_only_when_fusion_invalidates_body(self):
        controller = GyroidVolumePreviewController()
        current = body()
        mesh = object()
        controller.replace_transactionally(lambda: current)
        controller.remember_snapshot(mesh, "Preview")
        inserted = []
        self.assertIs(
            controller.restore_if_missing(
                lambda candidate_mesh, name: inserted.append(
                    (candidate_mesh, name)
                )
            ),
            current,
        )
        self.assertEqual(inserted, [])
        current.isValid = False
        restored = body()
        result = controller.restore_if_missing(
            lambda candidate_mesh, name: (
                inserted.append((candidate_mesh, name)) or restored
            )
        )
        self.assertIs(result, restored)
        self.assertEqual(inserted, [(mesh, "Preview")])
        self.assertEqual(controller.owned_body_count, 1)


class ParameterBankAndEventTests(unittest.TestCase):
    def setUp(self):
        self.controls = {
            "width": SimpleNamespace(value=6.0),
            "depth": SimpleNamespace(value=6.0),
            "height": SimpleNamespace(value=6.0),
            "cells_x": SimpleNamespace(value=1),
            "cells_y": SimpleNamespace(value=1),
            "cells_z": SimpleNamespace(value=1),
        }
        self.state = TPMSParameterBankState.from_controls(self.controls)

    @staticmethod
    def _assign(bank, controls):
        for parameter_id, value in bank.items():
            controls[parameter_id].value = value

    def test_repeated_switching_restores_both_independent_banks(self):
        for parameter_id, value in (
            ("width", 6.5),
            ("depth", 4.0),
            ("height", 2.5),
        ):
            self.controls[parameter_id].value = value
            self.state.handle_edit(parameter_id, self.controls)
        self.state.transition(
            "cell_count",
            self.controls,
            lambda bank: self._assign(bank, self.controls),
        )
        for parameter_id, value in (
            ("cells_x", 3),
            ("cells_y", 2),
            ("cells_z", 1),
        ):
            self.controls[parameter_id].value = value
            self.state.handle_edit(parameter_id, self.controls)

        for _ in range(5):
            for parameter_id in ("width", "depth", "height"):
                self.controls[parameter_id].value = 6.0
            self.state.transition(
                "dimensions",
                self.controls,
                lambda bank: self._assign(bank, self.controls),
            )
            self.assertEqual(
                tuple(
                    self.controls[item].value
                    for item in ("width", "depth", "height")
                ),
                (6.5, 4.0, 2.5),
            )
            for parameter_id in ("cells_x", "cells_y", "cells_z"):
                self.controls[parameter_id].value = 1
            self.state.transition(
                "cell_count",
                self.controls,
                lambda bank: self._assign(bank, self.controls),
            )
            self.assertEqual(
                tuple(
                    self.controls[item].value
                    for item in ("cells_x", "cells_y", "cells_z")
                ),
                (3, 2, 1),
            )

    def test_editing_one_bank_never_overwrites_the_other(self):
        before = self.state.values
        self.controls["cells_x"].value = 3
        self.assertFalse(
            self.state.handle_edit("cells_x", self.controls)
        )
        self.assertEqual(self.state.values[0], before[0])
        cell_bank = self.state.values[1]
        self.controls["width"].value = 6.5
        self.state.handle_edit("width", self.controls)
        self.assertEqual(self.state.values[1], cell_bank)

    def test_active_edit_updates_only_the_event_semantic_field(self):
        self.state.transition(
            "cell_count",
            self.controls,
            lambda bank: self._assign(bank, self.controls),
        )
        self.controls["cells_y"].value = 99
        event_control = SimpleNamespace(value=4)
        self.assertTrue(self.state.handle_edit(
            "cells_x", self.controls, edited_value=event_control.value
        ))
        self.assertEqual(
            self.state.cell_counts,
            {"cells_x": 4, "cells_y": 1, "cells_z": 1},
        )
        self.assertEqual(
            self.state.dimensions,
            {"width": 6.0, "depth": 6.0, "height": 6.0},
        )

    def test_request_boundary_syncs_only_the_live_active_bank(self):
        original_dimensions = dict(self.state.dimensions)
        self.state.transition(
            "cell_count",
            self.controls,
            lambda bank: self._assign(bank, self.controls),
        )
        self.controls["cells_x"].value = 4
        self.controls["cells_y"].value = 2
        self.controls["cells_z"].value = 1
        self.assertTrue(
            self.state.sync_active_controls(self.controls, "manual_preview")
        )
        self.assertEqual(
            self.state.cell_counts,
            {"cells_x": 4, "cells_y": 2, "cells_z": 1},
        )
        self.assertEqual(self.state.dimensions, original_dimensions)

    def test_programmatic_restore_events_are_ignored_under_guard(self):
        callbacks = []

        class EmittingControl:
            def __init__(self, parameter_id, value):
                self.parameter_id = parameter_id
                self._value = value

            @property
            def value(self):
                return self._value

            @value.setter
            def value(self, value):
                self._value = value
                callbacks.append(self.parameter_id)
                self_state.handle_edit(
                    self.parameter_id,
                    emitting,
                    event_id="gyroidVolume_{}".format(self.parameter_id),
                )

        emitting = {
            parameter_id: EmittingControl(parameter_id, control.value)
            for parameter_id, control in self.controls.items()
        }
        self_state = TPMSParameterBankState.from_controls(emitting)
        emitting["width"].value = 6.5
        emitting["depth"].value = 4.0
        emitting["height"].value = 2.5
        self_state.transition(
            "cell_count",
            emitting,
            lambda bank: self._assign(bank, emitting),
        )
        emitting["cells_x"].value = 3
        emitting["cells_y"].value = 2
        emitting["cells_z"].value = 1

        for _ in range(5):
            self_state.transition(
                "dimensions",
                emitting,
                lambda bank: self._assign(bank, emitting),
            )
            self.assertEqual(
                tuple(emitting[item].value for item in (
                    "width", "depth", "height"
                )),
                (6.5, 4.0, 2.5),
            )
            self_state.transition(
                "cell_count",
                emitting,
                lambda bank: self._assign(bank, emitting),
            )
            self.assertEqual(
                tuple(emitting[item].value for item in (
                    "cells_x", "cells_y", "cells_z"
                )),
                (3, 2, 1),
            )
        self.assertGreater(len(callbacks), 0)
        self.assertTrue(
            any(item.ignored_during_restoration for item in self_state.trace)
        )

    def test_reverse_order_and_one_preview_request_per_switch(self):
        requests = []
        self.state.transition(
            "cell_count",
            self.controls,
            lambda bank: (
                self._assign(bank, self.controls),
                requests.append("cell_count"),
            ),
        )
        for parameter_id, value in (
            ("cells_x", 4),
            ("cells_y", 3),
            ("cells_z", 2),
        ):
            self.controls[parameter_id].value = value
            self.state.handle_edit(parameter_id, self.controls)
        self.state.transition(
            "dimensions",
            self.controls,
            lambda bank: (
                self._assign(bank, self.controls),
                requests.append("dimensions"),
            ),
        )
        for parameter_id, value in (
            ("width", 8.0),
            ("depth", 4.5),
            ("height", 3.0),
        ):
            self.controls[parameter_id].value = value
            self.state.handle_edit(parameter_id, self.controls)
        self.state.transition(
            "cell_count",
            self.controls,
            lambda bank: (
                self._assign(bank, self.controls),
                requests.append("cell_count"),
            ),
        )
        self.assertEqual(
            tuple(self.controls[item].value for item in (
                "cells_x", "cells_y", "cells_z"
            )),
            (4, 3, 2),
        )
        self.state.transition(
            "dimensions",
            self.controls,
            lambda bank: (
                self._assign(bank, self.controls),
                requests.append("dimensions"),
            ),
        )
        self.assertEqual(
            tuple(self.controls[item].value for item in (
                "width", "depth", "height"
            )),
            (8.0, 4.5, 3.0),
        )
        self.assertEqual(
            requests,
            ["cell_count", "dimensions", "cell_count", "dimensions"],
        )

    def test_hidden_events_before_and_during_mode_event_are_ignored(self):
        self.controls["cells_x"].value = 9
        self.assertFalse(
            self.state.handle_edit(
                "cells_x", self.controls, event_id="hidden-before"
            )
        )
        self.assertEqual(dict(self.state.values[1])["cells_x"], 1)

        ignored = []

        def visibility_events(bank):
            ignored.append(
                self.state.handle_edit(
                    "cells_x", self.controls, event_id="hidden-during"
                )
            )
            self._assign(bank, self.controls)

        self.state.transition(
            "cell_count", self.controls, visibility_events
        )
        self.assertEqual(ignored, [False])
        self.assertEqual(self.controls["cells_x"].value, 1)

    def test_event_ids_are_classified_before_parameter_prefix(self):
        classify = lambda input_id: classify_tpms_input_event(
            input_id,
            "gyroidVolume_",
            "gyroidVolumeAutoPreview",
            "gyroidVolumePreview",
            "gyroidVolumeGroup_",
            "gyroidVolumeDomainDiagnostic_",
        )
        self.assertIs(
            classify("gyroidVolume_domain_mode"),
            TPMSInputEventKind.GEOMETRY,
        )
        self.assertIs(
            classify("gyroidVolumeAutoPreview"),
            TPMSInputEventKind.PREVIEW_POLICY,
        )
        for group_id in ("geometry", "domain", "quality", "advanced"):
            self.assertIs(
                classify("gyroidVolumeGroup_{}".format(group_id)),
                TPMSInputEventKind.DISPLAY_ONLY,
            )
        self.assertIs(
            classify("gyroidVolumeDomainDiagnostic_effective_cells_x"),
            TPMSInputEventKind.DIAGNOSTIC,
        )


class TPMSUITraceTests(unittest.TestCase):
    def _state(self):
        controls = {
            "width": SimpleNamespace(value=6.5),
            "depth": SimpleNamespace(value=4.0),
            "height": SimpleNamespace(value=2.5),
            "cells_x": SimpleNamespace(value=3),
            "cells_y": SimpleNamespace(value=2),
            "cells_z": SimpleNamespace(value=1),
        }
        return controls, TPMSParameterBankState.from_controls(controls)

    def test_disabled_tracing_emits_nothing(self):
        output = []
        controls, state = self._state()
        tracer = TPMSUITracer(output.append)
        tracer.stage(
            "command_initialization", state, controls, "dimensions"
        )
        tracer.emit("input_changed", input_id="gyroidVolume_width")
        self.assertEqual(output, [])
        self.assertEqual(tracer.sequence, 0)

    def test_tracing_does_not_change_state_or_preview_request_count(self):
        def run(enabled):
            output = []
            controls, state = self._state()
            tracer = TPMSUITracer(output.append, enabled=enabled)
            state.set_observer(
                lambda stage, live, fields: tracer.stage(
                    stage, state, live, "cell_count", **fields
                )
            )
            requests = []
            state.transition(
                "cell_count",
                controls,
                lambda bank: requests.append("request"),
            )
            return state.values, state.active_mode, len(requests)

        self.assertEqual(run(False), run(True))

    def test_nested_records_are_ordered_and_include_required_fields(self):
        output = []
        controls, state = self._state()
        tracer = TPMSUITracer(output.append, enabled=True)
        before = tracer.state_fields(state, controls, "dimensions")
        tracer.emit(
            "input_changed",
            input_id="gyroidVolume_domain_mode",
            classification="geometry",
            input_visible=True,
            input_enabled=True,
            nested=False,
            accepted=True,
            reason="Domain Mode transition completed",
            preview_request_produced=True,
            effective_request_identity={"resolved_dimensions": [60, 40, 20]},
            before=before,
            after=before,
        )
        tracer.emit(
            "input_changed",
            input_id="gyroidVolume_cells_x",
            classification="geometry",
            input_visible=True,
            input_enabled=True,
            nested=True,
            accepted=False,
            reason="event ignored during restoration",
            preview_request_produced=False,
            effective_request_identity=None,
            before=before,
            after=before,
        )
        records = [
            json.loads(line[len(TRACE_PREFIX) + 1:])
            for line in output
        ]
        self.assertEqual([item["seq"] for item in records], [1, 2])
        required = {
            "input_id",
            "classification",
            "input_visible",
            "input_enabled",
            "nested",
            "accepted",
            "reason",
            "preview_request_produced",
            "effective_request_identity",
            "before",
            "after",
        }
        self.assertTrue(required.issubset(records[0]))
        for side in ("before", "after"):
            self.assertTrue({
                "dropdown_mode",
                "state_active_mode",
                "guard_depth",
                "dimensions_bank",
                "cell_count_bank",
                "live_dimensions",
                "live_cell_counts",
            }.issubset(records[0][side]))

    def test_same_simulated_sequence_is_deterministic(self):
        def run():
            output = []
            controls, state = self._state()
            tracer = TPMSUITracer(output.append, enabled=True)
            state.set_observer(
                lambda stage, live, fields: tracer.stage(
                    stage, state, live, "cell_count", **fields
                )
            )
            state.transition("cell_count", controls, lambda bank: None)
            return output

        self.assertEqual(run(), run())


class GroupedInputTests(unittest.TestCase):
    @staticmethod
    def _inputs():
        inputs = FakeCommandInputs()
        adsk_core = SimpleNamespace(
            DropDownStyles=SimpleNamespace(
                TextListDropDownStyle="text-list"
            ),
            ValueInput=SimpleNamespace(
                createByString=lambda expression: SimpleNamespace(
                    expression=expression,
                    value=(
                        float(expression.split()[0])
                        if expression.endswith(" cm")
                        else float(expression.split()[0]) / 10.0
                    )
                )
            ),
        )
        groups, controls = _create_grouped_parameter_inputs(
            inputs, adsk_core, VOLUME_PARAMETER_DEFINITIONS
        )
        state = TPMSParameterBankState.from_definitions(
            VOLUME_PARAMETER_DEFINITIONS
        )
        bank_controls, current_ids = _create_domain_bank_controls(
            groups["domain"].children,
            adsk_core,
            VOLUME_PARAMETER_DEFINITIONS,
            "dimensions",
            1,
            state.dimensions,
        )
        controls.update(bank_controls)
        period = next(
            item for item in VOLUME_PARAMETER_DEFINITIONS
            if item.parameter_id == "period"
        )
        controls.update(_create_parameter_inputs(
            groups["domain"].children, adsk_core, (period,)
        ))
        return inputs, groups, controls, state, current_ids, adsk_core

    @staticmethod
    def _switch(
        mode, generation, groups, controls, state, current_ids, adsk_core
    ):
        result = {}

        def replace(bank):
            success, readback, new_ids = _replace_active_domain_bank(
                mode,
                bank,
                controls,
                groups["domain"].children,
                adsk_core,
                VOLUME_PARAMETER_DEFINITIONS,
                generation,
                current_ids,
                state,
            )
            result.update(success=success, readback=readback)
            current_ids.clear()
            current_ids.update(new_ids)

        state.transition(mode, controls, replace)
        return result

    def test_group_order_labels_and_expansion_defaults(self):
        inputs, groups, controls, _, _, _ = self._inputs()
        self.assertEqual(
            tuple(groups),
            tuple(item[0] for item in _GROUP_DEFINITIONS),
        )
        self.assertEqual(
            [groups[item].name for item in (
                "geometry", "domain", "quality", "advanced"
            )],
            ["TPMS / Geometry", "Domain", "Quality", "Advanced"],
        )
        self.assertEqual(
            [groups[item].isExpanded for item in (
                "geometry", "domain", "quality", "advanced"
            )],
            [True, True, False, False],
        )
        self.assertEqual(
            {"width", "depth", "height"},
            {item for item in controls if item in (
                "width", "depth", "height", "cells_x", "cells_y", "cells_z"
            )},
        )
        for group_id in ("geometry", "domain", "quality", "advanced"):
            self.assertIn(_group_input_id(group_id), inputs.items)
        self.assertIn(
            "boundary_mode", _GROUP_DEFINITIONS[0][3]
        )
        self.assertNotIn(
            "boundary_mode", _GROUP_DEFINITIONS[3][3]
        )

    def test_nested_bank_groups_are_absent_and_only_active_bank_exists(self):
        inputs, groups, controls, _, current_ids, _ = self._inputs()
        self.assertEqual(set(groups), {
            "geometry", "domain", "quality", "advanced"
        })
        self.assertFalse(any(
            input_id.startswith("gyroidVolumeGroup_domain_")
            for input_id in inputs.items
        ))
        self.assertEqual(set(current_ids.values()), {
            "width", "depth", "height"
        })
        self.assertFalse(any(item in controls for item in (
            "cells_x", "cells_y", "cells_z"
        )))

    def test_recreated_dimension_controls_request_mm_display_units(self):
        _, _, controls, _, _, _ = self._inputs()
        self.assertEqual(
            {
                item: controls[item].initialExpression
                for item in ("width", "depth", "height")
            },
            {
                "width": "60.0 mm",
                "depth": "60.0 mm",
                "height": "60.0 mm",
            },
        )

    def test_replacement_uses_new_ids_and_removes_old_controls(self):
        inputs, groups, controls, state, current_ids, adsk_core = self._inputs()
        old_controls = [controls[item] for item in (
            "width", "depth", "height"
        )]
        result = self._switch(
            "cell_count", 2, groups, controls, state, current_ids, adsk_core
        )
        self.assertTrue(result["success"])
        self.assertTrue(all(item.deleted for item in old_controls))
        self.assertFalse(any(item in controls for item in (
            "width", "depth", "height"
        )))
        self.assertEqual(set(current_ids), {
            _domain_bank_control_id(item, "cell_count", 2)
            for item in ("cells_x", "cells_y", "cells_z")
        })
        self.assertTrue(set(current_ids).issubset(inputs.items))

    def test_live_banks_survive_ten_switches_with_each_preview_policy(self):
        for auto_preview in (True, False):
            with self.subTest(auto_preview=auto_preview):
                _, groups, controls, state, current_ids, adsk_core = self._inputs()
                _update_parameter_visibility(
                    controls, VOLUME_PARAMETER_DEFINITIONS
                )
                requests = []
                generation = 1

                def select(mode):
                    label = (
                        "Dimensions"
                        if mode == "dimensions"
                        else "Cell Count"
                    )
                    controls["domain_mode"].selectedItem = next(
                        item
                        for item in controls[
                            "domain_mode"
                        ].listItems.items
                        if item.name == label
                    )

                    nonlocal generation
                    generation += 1
                    result = self._switch(
                        mode,
                        generation,
                        groups,
                        controls,
                        state,
                        current_ids,
                        adsk_core,
                    )
                    self.assertTrue(result["success"])
                    requests.append((mode, auto_preview))

                for parameter_id, value in (
                    ("width", 6.5),
                    ("depth", 4.0),
                    ("height", 2.5),
                ):
                    controls[parameter_id].value = value
                    state.handle_edit(parameter_id, controls)
                select("cell_count")
                for parameter_id, value in (
                    ("cells_x", 3),
                    ("cells_y", 2),
                    ("cells_z", 1),
                ):
                    controls[parameter_id].value = value
                    state.handle_edit(parameter_id, controls)

                for _ in range(10):
                    select("dimensions")
                    self.assertEqual(
                        tuple(
                            controls[item].value
                            for item in ("width", "depth", "height")
                        ),
                        (6.5, 4.0, 2.5),
                    )
                    select("cell_count")
                    self.assertEqual(
                        tuple(
                            controls[item].value
                            for item in ("cells_x", "cells_y", "cells_z")
                        ),
                        (3, 2, 1),
                    )

                select("dimensions")
                for parameter_id, value in (
                    ("width", 8.0),
                    ("depth", 4.5),
                    ("height", 3.0),
                ):
                    controls[parameter_id].value = value
                    state.handle_edit(parameter_id, controls)
                select("cell_count")
                self.assertEqual(
                    tuple(
                            controls[item].value
                        for item in ("cells_x", "cells_y", "cells_z")
                    ),
                    (3, 2, 1),
                )
                for parameter_id, value in (
                    ("cells_x", 4),
                    ("cells_y", 3),
                    ("cells_z", 2),
                ):
                    controls[parameter_id].value = value
                    state.handle_edit(parameter_id, controls)
                select("dimensions")
                self.assertEqual(
                    tuple(
                        controls[item].value
                        for item in ("width", "depth", "height")
                    ),
                    (8.0, 4.5, 3.0),
                )
                self.assertEqual(len(requests), 24)

    def test_group_expansion_does_not_mutate_banks(self):
        _, groups, _, state, _, _ = self._inputs()
        before = state.values
        groups["domain"].isExpanded = False
        groups["domain"].isExpanded = True
        self.assertEqual(state.values, before)


if __name__ == "__main__":
    unittest.main()
