"""Fusion lifecycle for the independent TPMS Volume command."""

import traceback
from typing import List


COMMAND_ID = "NatureGeneratorGyroidVolume"
COMMAND_NAME = "TPMS Volume"
COMMAND_DESCRIPTION = "Generate an analytical TPMS volume MeshBody."
WORKSPACE_ID = "FusionSolidEnvironment"
PANEL_ID = "SolidScriptsAddinsPanel"
PARAMETER_PREFIX = "gyroidVolume_"
PREVIEW_INPUT_ID = "gyroidVolumePreview"
AUTO_PREVIEW_INPUT_ID = "gyroidVolumeAutoPreview"
PREVIEW_STATUS_INPUT_ID = "gyroidVolumePreviewStatus"
TRACE_INPUT_ID = "gyroidVolumeTrace"
GROUP_PREFIX = "gyroidVolumeGroup_"
PREVIEW_NAME = "NatureGenerator Preview — TPMS — Gyroid"
FINAL_NAME = "NatureGenerator — TPMS — Gyroid"
DOMAIN_DIAGNOSTIC_PREFIX = "gyroidVolumeDomainDiagnostic_"

_GROUP_DEFINITIONS = (
    (
        "geometry",
        "TPMS / Geometry",
        True,
        (
            "tpms_type",
            "geometry_mode",
            "wall_thickness",
            "boundary_mode",
        ),
    ),
    (
        "domain",
        "Domain",
        True,
        (
            "domain_mode",
        ),
    ),
    (
        "quality",
        "Quality",
        False,
        (
            "preview_quality",
            "resolution_policy",
            "resolution_x",
            "resolution_y",
            "resolution_z",
            "samples_per_cell",
        ),
    ),
    (
        "advanced",
        "Advanced",
        False,
        (
            "iso_value",
            "phase_x",
            "phase_y",
            "phase_z",
        ),
    ),
)

_DOMAIN_DIAGNOSTIC_DEFINITIONS = (
    ("effective_cells_x", "Effective Cells X", "dimensions"),
    ("effective_cells_y", "Effective Cells Y", "dimensions"),
    ("effective_cells_z", "Effective Cells Z", "dimensions"),
    ("calculated_width", "Calculated Width", "cell_count"),
    ("calculated_depth", "Calculated Depth", "cell_count"),
    ("calculated_height", "Calculated Height", "cell_count"),
)

_TYPE_DISPLAY_NAMES = {
    "gyroid": "Gyroid",
    "schwarz_p": "Schwarz P",
    "diamond": "Diamond",
    "neovius": "Neovius",
}


def _body_name(tpms_type, preview):
    prefix = (
        "NatureGenerator Preview — TPMS — "
        if preview
        else "NatureGenerator — TPMS — "
    )
    return prefix + _TYPE_DISPLAY_NAMES[tpms_type.value]

_handlers: List[object] = []
_command_handler_groups: List[List[object]] = []
_preview_controllers: List[object] = []
_started = False


class GyroidVolumeFusionError(RuntimeError):
    pass


def _parameter_input_id(parameter_id):
    return "{}{}".format(PARAMETER_PREFIX, parameter_id)


def _domain_diagnostic_input_id(diagnostic_id):
    return "{}{}".format(DOMAIN_DIAGNOSTIC_PREFIX, diagnostic_id)


def _group_input_id(group_id):
    return "{}{}".format(GROUP_PREFIX, group_id)


def _domain_bank_control_id(parameter_id, mode, generation):
    return "{}{}_{}_{}".format(
        PARAMETER_PREFIX, parameter_id, mode, generation
    )


def _create_parameter_inputs(inputs, adsk_core, definitions):
    created = {}
    for definition in definitions:
        input_id = _parameter_input_id(definition.parameter_id)
        if definition.value_type == "length":
            control = inputs.addValueInput(
                input_id,
                definition.display_name,
                definition.unit,
                adsk_core.ValueInput.createByString(
                    "{} {}".format(
                        definition.default_value, definition.unit
                    )
                ),
            )
        elif definition.value_type == "integer":
            control = inputs.addIntegerSpinnerCommandInput(
                input_id,
                definition.display_name,
                int(definition.minimum),
                int(definition.maximum),
                1,
                int(definition.default_value),
            )
        elif definition.value_type == "float":
            step = max(
                0.01,
                (
                    float(definition.maximum)
                    - float(definition.minimum)
                ) / 100.0,
            )
            control = inputs.addFloatSpinnerCommandInput(
                input_id,
                definition.display_name,
                definition.unit,
                float(definition.minimum),
                float(definition.maximum),
                step,
                float(definition.default_value),
            )
        elif definition.value_type == "enum":
            control = inputs.addDropDownCommandInput(
                input_id,
                definition.display_name,
                adsk_core.DropDownStyles.TextListDropDownStyle,
            )
            for value, display_name in definition.choices:
                control.listItems.add(
                    display_name, value == definition.default_value, ""
                )
        else:
            raise ValueError("unsupported volume parameter type")
        created[definition.parameter_id] = control
    return created


def _create_grouped_parameter_inputs(inputs, adsk_core, definitions):
    by_id = {
        definition.parameter_id: definition for definition in definitions
    }
    groups = {}
    created = {}
    for group_id, display_name, expanded, parameter_ids in _GROUP_DEFINITIONS:
        group = inputs.addGroupCommandInput(
            _group_input_id(group_id), display_name
        )
        group.isExpanded = expanded
        groups[group_id] = group
        group_definitions = tuple(by_id[item] for item in parameter_ids)
        created.update(
            _create_parameter_inputs(
                group.children, adsk_core, group_definitions
            )
        )
    expected = set(by_id) - {
        "width", "depth", "height", "cells_x", "cells_y", "cells_z",
        "period",
    }
    if set(created) != expected:
        missing = sorted(expected - set(created))
        extra = sorted(set(created) - expected)
        raise ValueError(
            "parameter group metadata mismatch; missing={}, extra={}".format(
                missing, extra
            )
        )
    return groups, created


def _create_domain_bank_controls(
    inputs,
    adsk_core,
    definitions,
    mode,
    generation,
    bank,
):
    """Create one visible bank with generation-specific Fusion IDs."""

    from fusion.tpms_ui_state import (
        CELL_COUNT_PARAMETER_IDS,
        DIMENSION_PARAMETER_IDS,
    )

    by_id = {
        definition.parameter_id: definition for definition in definitions
    }
    parameter_ids = (
        DIMENSION_PARAMETER_IDS
        if mode == "dimensions"
        else CELL_COUNT_PARAMETER_IDS
    )
    controls = {}
    ids = {}
    for parameter_id in parameter_ids:
        definition = by_id[parameter_id]
        input_id = _domain_bank_control_id(
            parameter_id, mode, generation
        )
        if definition.value_type == "length":
            # Fusion stores ValueCommandInput lengths internally in cm, but it
            # also uses the ValueInput expression to choose the displayed unit.
            # Keep the command-session bank in Fusion's internal cm while
            # recreating the user-facing controls with the declared mm unit.
            initial = adsk_core.ValueInput.createByString(
                "{} {}".format(
                    float(bank[parameter_id]) * 10.0,
                    definition.unit,
                )
            )
            control = inputs.addValueInput(
                input_id,
                definition.display_name,
                definition.unit,
                initial,
            )
        else:
            control = inputs.addIntegerSpinnerCommandInput(
                input_id,
                definition.display_name,
                int(definition.minimum),
                int(definition.maximum),
                1,
                int(bank[parameter_id]),
            )
        control.isVisible = True
        control.isEnabled = True
        controls[parameter_id] = control
        ids[input_id] = parameter_id
    return controls, ids


def _read_parameter_values(parameter_inputs, definitions, bank_state=None):
    values = {}
    for definition in definitions:
        if bank_state is not None and definition.parameter_id in (
            "width", "depth", "height"
        ):
            value = bank_state.dimensions[definition.parameter_id]
            values[definition.parameter_id] = definition.validate(
                float(value) * 10.0
            )
            continue
        if bank_state is not None and definition.parameter_id in (
            "cells_x", "cells_y", "cells_z"
        ):
            value = bank_state.cell_counts[definition.parameter_id]
            values[definition.parameter_id] = definition.validate(int(value))
            continue
        control = parameter_inputs[definition.parameter_id]
        if definition.value_type == "enum":
            selected = control.selectedItem
            if selected is None:
                raise ValueError(
                    "select {}".format(definition.display_name)
                )
            labels = {
                display_name: value
                for value, display_name in definition.choices
            }
            try:
                value = labels[selected.name]
            except KeyError as error:
                raise ValueError(
                    "unsupported {}".format(definition.display_name)
                ) from error
        else:
            value = control.value
        if definition.value_type == "length" and definition.unit == "mm":
            value = float(value) * 10.0
        elif definition.value_type == "integer":
            value = int(value)
        elif definition.value_type != "enum":
            value = float(value)
        values[definition.parameter_id] = definition.validate(value)
    return values


def _selected_enum_value(control, definition):
    selected = control.selectedItem
    if selected is None:
        return None
    labels = {
        display_name: value
        for value, display_name in definition.choices
    }
    return labels.get(selected.name)


def _create_domain_diagnostic_inputs(inputs):
    created = {}
    for diagnostic_id, display_name, _ in (
        _DOMAIN_DIAGNOSTIC_DEFINITIONS
    ):
        created[diagnostic_id] = inputs.addTextBoxCommandInput(
            _domain_diagnostic_input_id(diagnostic_id),
            display_name,
            "",
            1,
            True,
        )
    return created


def _format_diagnostic(value):
    return "{:.6g}".format(value)


def _update_domain_diagnostics(
    parameter_inputs, diagnostic_inputs, definitions, bank_state=None
):
    """Update read-only resolved values without mutating either input bank."""

    from volume import DomainMode, resolve_domain

    values = _read_parameter_values(
        parameter_inputs, definitions, bank_state
    )
    mode = DomainMode(values["domain_mode"])
    domain = resolve_domain(
        mode,
        values["width"],
        values["depth"],
        values["height"],
        values["cells_x"],
        values["cells_y"],
        values["cells_z"],
        values["period"],
    )
    _write_domain_diagnostics(diagnostic_inputs, domain)
    return domain


def _write_domain_diagnostics(diagnostic_inputs, domain):
    """Present one already-resolved immutable Domain snapshot."""

    effective = domain.effective_cell_counts
    dimensions = domain.resolved_dimensions
    diagnostic_values = {
        "effective_cells_x": _format_diagnostic(effective[0]),
        "effective_cells_y": _format_diagnostic(effective[1]),
        "effective_cells_z": _format_diagnostic(effective[2]),
        "calculated_width": "{} mm".format(
            _format_diagnostic(dimensions[0])
        ),
        "calculated_depth": "{} mm".format(
            _format_diagnostic(dimensions[1])
        ),
        "calculated_height": "{} mm".format(
            _format_diagnostic(dimensions[2])
        ),
    }
    for diagnostic_id, _, visible_mode in _DOMAIN_DIAGNOSTIC_DEFINITIONS:
        control = diagnostic_inputs[diagnostic_id]
        control.text = diagnostic_values[diagnostic_id]
        control.isVisible = domain.mode.value == visible_mode


def _update_parameter_visibility(parameter_inputs, definitions):
    """Apply generic metadata visibility without resetting control values."""

    by_id = {
        definition.parameter_id: definition for definition in definitions
    }
    for definition in definitions:
        if definition.parameter_id in (
            "width", "depth", "height", "cells_x", "cells_y", "cells_z"
        ):
            continue
        visible = True
        if definition.visible_when:
            source_id, allowed_values = definition.visible_when
            source_definition = by_id[source_id]
            source_value = _selected_enum_value(
                parameter_inputs[source_id], source_definition
            )
            visible = source_value in allowed_values
        parameter_inputs[definition.parameter_id].isVisible = visible


def _replace_active_domain_bank(
    mode,
    stored_bank,
    parameter_inputs,
    domain_inputs,
    adsk_core,
    definitions,
    generation,
    current_ids,
    bank_state,
    tracer=None,
):
    """Replace only the active flat bank using fresh Fusion input IDs."""

    from fusion.tpms_ui_state import (
        CELL_COUNT_PARAMETER_IDS,
        DIMENSION_PARAMETER_IDS,
    )

    parameter_ids = (
        DIMENSION_PARAMETER_IDS
        if mode == "dimensions"
        else CELL_COUNT_PARAMETER_IDS
    )

    def trace(stage, **fields):
        if tracer is not None:
            tracer.stage(
                stage,
                bank_state,
                parameter_inputs,
                mode,
                **fields
            )

    trace(
        "domain_bank_replacement_begin",
        outgoing_control_ids=sorted(current_ids),
        destination_generation=generation,
    )
    for input_id, parameter_id in tuple(current_ids.items()):
        control = parameter_inputs.pop(parameter_id, None)
        if control is not None:
            control.deleteMe()
    controls, new_ids = _create_domain_bank_controls(
        domain_inputs,
        adsk_core,
        definitions,
        mode,
        generation,
        stored_bank,
    )
    parameter_inputs.update(controls)
    readback = {
        parameter_id: parameter_inputs[parameter_id].value
        for parameter_id in parameter_ids
    }

    expected = {
        parameter_id: stored_bank[parameter_id]
        for parameter_id in parameter_ids
    }
    success = readback == expected
    trace(
        "domain_bank_replacement_complete",
        active_control_ids=sorted(new_ids),
        destination_generation=generation,
        expected=expected,
        readback=readback,
        success=success,
    )
    return success, readback, new_ids


def _update_preview_status(status_input, coordinator, app):
    if status_input.text == coordinator.status:
        return
    status_input.text = coordinator.status
    app.log(coordinator.status)


def _verify_command_integrity(
    command,
    parameter_inputs,
    diagnostic_inputs,
    preview_input,
    auto_preview_input,
    status_input,
):
    """Reject a partially constructed TPMS command before it can open."""

    required_parameters = {
        "tpms_type", "geometry_mode", "wall_thickness", "boundary_mode",
        "domain_mode", "width", "depth", "height", "period",
        "preview_quality", "resolution_x", "resolution_y", "resolution_z",
        "resolution_policy", "samples_per_cell",
        "iso_value", "phase_x", "phase_y", "phase_z",
    }
    missing = sorted(required_parameters - set(parameter_inputs))
    required_diagnostics = {
        item[0] for item in _DOMAIN_DIAGNOSTIC_DEFINITIONS
    }
    missing.extend(
        "diagnostic:{}".format(item)
        for item in sorted(required_diagnostics - set(diagnostic_inputs))
    )
    for label, control in (
        ("Preview", preview_input),
        ("Auto Preview", auto_preview_input),
        ("Preview Status", status_input),
        ("OK", getattr(command, "execute", None)),
        ("Cancel", getattr(command, "destroy", None)),
    ):
        if control is None:
            missing.append(label)
    if missing:
        raise GyroidVolumeFusionError(
            "TPMS Volume command creation was incomplete; missing: {}. "
            "Close the command and restart the add-in.".format(
                ", ".join(missing)
            )
        )


def _panel(ui, workspace):
    global_panels = getattr(ui, "allToolbarPanels", None)
    found = global_panels.itemById(PANEL_ID) if global_panels else None
    return found or workspace.toolbarPanels.itemById(PANEL_ID)


def _delete_command(ui, panel):
    control = panel.controls.itemById(COMMAND_ID) if panel else None
    if control is not None:
        control.deleteMe()
    definition = ui.commandDefinitions.itemById(COMMAND_ID)
    if definition is not None:
        definition.deleteMe()


def start(context=None):
    import adsk.core  # type: ignore[import-not-found]

    from commands.gyroid_volume import execute_tpms_volume
    from fusion.gyroid_volume_preview import GyroidVolumePreviewController
    from fusion.tpms_preview_coordinator import TPMSPreviewCoordinator
    from fusion.tpms_ui_trace import TPMSUITracer
    from fusion.tpms_ui_state import (
        TPMSInputEventKind,
        TPMSParameterBankState,
        classify_tpms_input_event,
    )
    from fusion.volume_mesh_builder import VolumeMeshBuilder
    from volume import (
        BoundaryMode,
        DomainMode,
        GeometryMode,
        GyroidVolumeRequest,
        PreviewQuality,
        ResolutionPolicy,
        TPMSType,
        VOLUME_PARAMETER_DEFINITIONS,
        VolumeExecutionContext,
        preview_request_identity,
    )

    global _started
    app = adsk.core.Application.get()
    ui = app.userInterface if app else None
    if ui is None:
        raise GyroidVolumeFusionError("Fusion user interface is unavailable")
    if _started:
        app.log("Gyroid Volume startup already completed")
        return

    class Trigger:
        def __init__(self):
            self.pending = False
            self.restore = False

    def read_request(parameter_inputs, bank_state, execution_context):
        values = _read_parameter_values(
            parameter_inputs, VOLUME_PARAMETER_DEFINITIONS, bank_state
        )
        return GyroidVolumeRequest(
            execution_context=execution_context,
            boundary_mode=BoundaryMode(values.pop("boundary_mode")),
            domain_mode=DomainMode(values.pop("domain_mode")),
            geometry_mode=GeometryMode(values.pop("geometry_mode")),
            preview_quality=PreviewQuality(values.pop("preview_quality")),
            resolution_policy=ResolutionPolicy(
                values.pop("resolution_policy")
            ),
            tpms_type=TPMSType(values.pop("tpms_type")),
            **values
        )

    def log_completion(label, result, insertion_time):
        estimate = result.cost_estimate
        resolution = estimate.effective_resolution
        domain = estimate.domain
        quality = (
            "\nQuality: {}".format(
                estimate.preview_quality.value.title()
            )
            if estimate.preview_quality is not None
            else ""
        )
        resolution_policy = "\nResolution Policy: {}".format(
            estimate.resolution_policy.value
        )
        if estimate.samples_per_cell is not None:
            resolution_policy += "\nSamples per Cell: {}".format(
                estimate.samples_per_cell
            )
        app.log(
            "{}\nType: {}{}{}\nDomain Mode: {}\nResolved Size: {:.6g} × "
            "{:.6g} × {:.6g} mm\nResolution: {} × {} × {}\n"
            "Spacing: {:.6g} × {:.6g} × {:.6g} mm\nIntervals/Cell: "
            "{:.6g} × {:.6g} × {:.6g}\nSamples: {:,}\nFaces: {:,}\n"
            "Core generation: {:.3f}s\n"
            "Fusion insertion: {:.3f}s\nTotal: {:.3f}s".format(
                label,
                _TYPE_DISPLAY_NAMES[estimate.tpms_type.value],
                quality,
                resolution_policy,
                domain.mode.value,
                *domain.resolved_dimensions,
                resolution[0],
                resolution[1],
                resolution[2],
                *estimate.sample_spacing,
                *estimate.intervals_per_cell,
                estimate.total_scalar_samples,
                result.statistics.face_count,
                result.timings.total_core,
                insertion_time,
                result.timings.total_core + insertion_time,
            )
        )

    class ExecuteHandler(adsk.core.CommandEventHandler):
        def __init__(
            self,
            parameter_inputs,
            bank_state,
            controller,
            coordinator,
            status_input,
        ):
            super().__init__()
            self.parameter_inputs = parameter_inputs
            self.bank_state = bank_state
            self.controller = controller
            self.coordinator = coordinator
            self.status_input = status_input

        def notify(self, args):
            try:
                self.coordinator.status = "Apply generating final geometry"
                _update_preview_status(
                    self.status_input, self.coordinator, app
                )
                self.bank_state.sync_active_controls(
                    self.parameter_inputs, "apply"
                )
                request = read_request(
                    self.parameter_inputs,
                    self.bank_state,
                    VolumeExecutionContext.APPLY,
                )
                insertion = []
                result, body = execute_tpms_volume(
                    request,
                    VolumeMeshBuilder().build,
                    _body_name(request.tpms_type, False),
                    insertion.append,
                )
                try:
                    log_completion(
                        "TPMS Volume Apply — {!r}".format(body.name),
                        result,
                        insertion[0],
                    )
                except Exception:
                    app.log(traceback.format_exc())
                self.controller.cleanup()
                self.coordinator.reset()
                self.coordinator.status = "Apply completed"
                _update_preview_status(
                    self.status_input, self.coordinator, app
                )
            except Exception as error:
                self.coordinator.status = "Apply failed: {}".format(error)
                _update_preview_status(
                    self.status_input, self.coordinator, app
                )
                app.log(traceback.format_exc())
                ui.messageBox(
                    "TPMS Volume failed: {}".format(error),
                    "TPMS Volume",
                )

    class InputChangedHandler(adsk.core.InputChangedEventHandler):
        def __init__(
            self,
            parameter_inputs,
            groups,
            domain_inputs,
            adsk_core,
            current_bank_ids,
            bank_generation,
            diagnostic_inputs,
            preview_input,
            auto_preview_input,
            status_input,
            coordinator,
            bank_state,
            tracer,
            trace_input,
            trigger,
        ):
            super().__init__()
            self.parameter_inputs = parameter_inputs
            self.groups = groups
            self.domain_inputs = domain_inputs
            self.adsk_core = adsk_core
            self.current_bank_ids = current_bank_ids
            self.bank_generation = bank_generation
            self.diagnostic_inputs = diagnostic_inputs
            self.preview_input = preview_input
            self.auto_preview_input = auto_preview_input
            self.status_input = status_input
            self.coordinator = coordinator
            self.bank_state = bank_state
            self.tracer = tracer
            self.trace_input = trace_input
            self.trigger = trigger

        def notify(self, args):
            changed = getattr(args, "input", None)
            changed_id = getattr(changed, "id", "") or ""
            event_kind = classify_tpms_input_event(
                changed_id,
                PARAMETER_PREFIX,
                AUTO_PREVIEW_INPUT_ID,
                PREVIEW_INPUT_ID,
                GROUP_PREFIX,
                DOMAIN_DIAGNOSTIC_PREFIX,
                TRACE_INPUT_ID,
            )
            accepted = False
            reason = "unhandled input"
            produced_request = False
            effective_request_count = 0
            effective_identity = None
            nested = self.bank_state.restoring
            resolved_parameter_id = None
            control_generation = None

            def domain_mode():
                definition = next(
                    item
                    for item in VOLUME_PARAMETER_DEFINITIONS
                    if item.parameter_id == "domain_mode"
                )
                return _selected_enum_value(
                    self.parameter_inputs["domain_mode"], definition
                )

            trace_before = (
                self.tracer.state_fields(
                    self.bank_state,
                    self.parameter_inputs,
                    domain_mode(),
                )
                if self.tracer.enabled
                else None
            )
            try:
                if event_kind is TPMSInputEventKind.TRACE_POLICY:
                    enabled = bool(self.trace_input.value)
                    if enabled:
                        self.tracer.set_enabled(True)
                        self.tracer.stage(
                            "command_initialization",
                            self.bank_state,
                            self.parameter_inputs,
                            domain_mode(),
                            reason="trace enabled by user",
                        )
                    else:
                        self.tracer.stage(
                            "trace_disabled",
                            self.bank_state,
                            self.parameter_inputs,
                            domain_mode(),
                        )
                        self.tracer.set_enabled(False)
                    accepted = True
                    reason = "trace policy updated"
                    return
                if event_kind is TPMSInputEventKind.PREVIEW_POLICY:
                    self.trigger.pending = self.coordinator.set_auto_preview(
                        bool(self.auto_preview_input.value)
                    )
                    self.trigger.restore = True
                    _update_preview_status(
                        self.status_input, self.coordinator, app
                    )
                    accepted = True
                    reason = "Preview policy updated"
                    return
                if event_kind is TPMSInputEventKind.MANUAL_PREVIEW:
                    try:
                        self.bank_state.sync_active_controls(
                            self.parameter_inputs, "manual_preview"
                        )
                        request = read_request(
                            self.parameter_inputs,
                            self.bank_state,
                            VolumeExecutionContext.PREVIEW,
                        )
                        effective_identity = preview_request_identity(request)
                        produced_request = True
                        self.coordinator.request(request, manual=True)
                        self.trigger.pending = True
                        self.trigger.restore = True
                        accepted = True
                        reason = "manual Preview request accepted"
                    except Exception as error:
                        self.trigger.pending = False
                        self.coordinator.mark_invalid(str(error))
                        reason = "manual Preview request invalid: {}".format(
                            error
                        )
                        ui.messageBox(
                            "Preview failed: {}".format(error),
                            "TPMS Volume Preview",
                        )
                    _update_preview_status(
                        self.status_input, self.coordinator, app
                    )
                    return
                if event_kind is TPMSInputEventKind.DISPLAY_ONLY:
                    self.trigger.restore = True
                    accepted = True
                    reason = "display-only Preview restoration requested"
                    return
                if event_kind is TPMSInputEventKind.DIAGNOSTIC:
                    reason = "read-only diagnostic input ignored"
                    return
                if event_kind is not TPMSInputEventKind.GEOMETRY:
                    reason = "unrelated input ignored"
                    return
                if changed_id in self.current_bank_ids:
                    parameter_id = self.current_bank_ids[changed_id]
                    resolved_parameter_id = parameter_id
                    control_generation = self.bank_generation
                    # Fusion owns the currently displayed control object. Keep
                    # the semantic lookup pointed at the exact object carried
                    # by this generation's event before any boundary sync.
                    self.parameter_inputs[parameter_id] = changed
                else:
                    parameter_id = changed_id[len(PARAMETER_PREFIX):]
                    resolved_parameter_id = parameter_id
                    bank_prefixes = tuple(
                        "{}_".format(item)
                        for item in (
                            "width", "depth", "height",
                            "cells_x", "cells_y", "cells_z",
                        )
                    )
                    if parameter_id.startswith(bank_prefixes):
                        reason = "stale removed Domain control event ignored"
                        return

                def update_request(
                    update_visibility=True, sync_active_bank=True
                ):
                    nonlocal accepted
                    nonlocal reason
                    nonlocal produced_request
                    nonlocal effective_identity
                    nonlocal effective_request_count
                    if update_visibility:
                        self.tracer.stage(
                            "visibility_update_begin",
                            self.bank_state,
                            self.parameter_inputs,
                            domain_mode(),
                        )
                        _update_parameter_visibility(
                            self.parameter_inputs,
                            VOLUME_PARAMETER_DEFINITIONS,
                        )
                        self.tracer.stage(
                            "visibility_update_end",
                            self.bank_state,
                            self.parameter_inputs,
                            domain_mode(),
                        )
                    try:
                        if sync_active_bank:
                            self.bank_state.sync_active_controls(
                                self.parameter_inputs, "preview_request"
                            )
                        request = read_request(
                            self.parameter_inputs,
                            self.bank_state,
                            VolumeExecutionContext.PREVIEW,
                        )
                        self.tracer.stage(
                            "diagnostic_update_begin",
                            self.bank_state,
                            self.parameter_inputs,
                            domain_mode(),
                            resolved_dimensions=(
                                request.domain.resolved_dimensions
                            ),
                            effective_cell_counts=(
                                request.domain.effective_cell_counts
                            ),
                        )
                        _write_domain_diagnostics(
                            self.diagnostic_inputs, request.domain
                        )
                        self.tracer.stage(
                            "diagnostic_update_end",
                            self.bank_state,
                            self.parameter_inputs,
                            domain_mode(),
                            resolved_dimensions=(
                                request.domain.resolved_dimensions
                            ),
                            effective_cell_counts=(
                                request.domain.effective_cell_counts
                            ),
                        )
                        effective_identity = preview_request_identity(request)
                        produced_request = True
                        self.preview_input.isEnabled = True
                        requested = self.coordinator.request(request)
                        effective_request_count = int(bool(requested))
                        self.trigger.pending = bool(
                            requested
                            and self.coordinator.auto_preview
                            and self.coordinator.pending is not None
                        )
                        self.trigger.restore = True
                        accepted = True
                        reason = "geometry input accepted"
                    except Exception as error:
                        self.preview_input.isEnabled = True
                        self.trigger.pending = False
                        self.coordinator.mark_invalid(str(error))
                        self.trigger.restore = True
                        reason = "geometry input invalid: {}".format(error)
                    _update_preview_status(
                        self.status_input, self.coordinator, app
                    )

                if parameter_id == "domain_mode":
                    mode = domain_mode()
                    if mode is None:
                        reason = "Domain Mode selection unavailable"
                        return
                    def present(stored_bank):
                        nonlocal accepted
                        nonlocal reason
                        next_generation = self.bank_generation + 1
                        success, readback, new_ids = (
                            _replace_active_domain_bank(
                            mode,
                            stored_bank,
                            self.parameter_inputs,
                            self.domain_inputs,
                            self.adsk_core,
                            VOLUME_PARAMETER_DEFINITIONS,
                            next_generation,
                            self.current_bank_ids,
                            self.bank_state,
                            self.tracer,
                        )
                        )
                        self.bank_generation = next_generation
                        self.current_bank_ids = new_ids
                        if not success:
                            message = (
                                "{} live controls no longer match the stored "
                                "parameter bank; "
                                "stored values were retained".format(
                                    mode.replace("_", " ").title()
                                )
                            )
                            self.coordinator.mark_invalid(message)
                            self.trigger.pending = False
                            self.trigger.restore = True
                            accepted = False
                            reason = "{}; readback={}".format(
                                message, readback
                            )
                            _update_preview_status(
                                self.status_input,
                                self.coordinator,
                                app,
                            )
                            return
                        update_request(update_visibility=False)
                        self.tracer.stage(
                            "effective_preview_request_count",
                            self.bank_state,
                            self.parameter_inputs,
                            mode,
                            count=effective_request_count,
                        )

                    try:
                        transitioned = self.bank_state.transition(
                            mode,
                            self.parameter_inputs,
                            present,
                            event_id=changed_id,
                            classification=event_kind.value,
                        )
                    except Exception as error:
                        message = (
                            "Domain controls could not be replaced: {}. "
                            "Close and reopen TPMS Volume."
                        ).format(error)
                        self.coordinator.mark_invalid(message)
                        self.trigger.pending = False
                        self.trigger.restore = True
                        reason = message
                        _update_preview_status(
                            self.status_input, self.coordinator, app
                        )
                        ui.messageBox(message, "TPMS Volume")
                        return
                    if not transitioned:
                        accepted = False
                        reason = (
                            "Domain Mode event ignored during restoration"
                        )
                    elif accepted:
                        reason = "Domain Mode transition completed"
                    return
                if not self.bank_state.handle_edit(
                    parameter_id,
                    self.parameter_inputs,
                    edited_value=getattr(changed, "value", None),
                    event_id=changed_id,
                    classification=event_kind.value,
                ):
                    reason = (
                        "event ignored during restoration"
                        if self.bank_state.restoring
                        else "inactive parameter bank event ignored"
                    )
                    return
                update_request(sync_active_bank=not bool(
                    self.bank_state.parameter_mode(parameter_id)
                ))
            finally:
                if self.tracer.enabled:
                    trace_after = self.tracer.state_fields(
                        self.bank_state,
                        self.parameter_inputs,
                        domain_mode(),
                    )
                    self.tracer.emit(
                        "input_changed",
                        input_id=changed_id,
                        classification=event_kind.value,
                        resolved_parameter_id=resolved_parameter_id,
                        control_generation=control_generation,
                        input_visible=bool(
                            getattr(changed, "isVisible", True)
                        ),
                        input_enabled=bool(
                            getattr(changed, "isEnabled", True)
                        ),
                        nested=nested,
                        accepted=accepted,
                        reason=reason,
                        preview_request_produced=produced_request,
                        effective_request_identity=effective_identity,
                        restore_trigger=self.trigger.restore,
                        core_generation_count=(
                            self.coordinator.generation_count
                        ),
                        before=trace_before or trace_after,
                        after=trace_after,
                    )

    class PreviewHandler(adsk.core.CommandEventHandler):
        def __init__(
            self, controller, coordinator, status_input, tracer, trigger
        ):
            super().__init__()
            self.controller = controller
            self.coordinator = coordinator
            self.status_input = status_input
            self.tracer = tracer
            self.trigger = trigger

        def notify(self, args):
            if not self.trigger.pending and not self.trigger.restore:
                return
            self.tracer.emit(
                "preview",
                stage="execute_preview_enter",
                pending=self.trigger.pending,
                restore=self.trigger.restore,
                owned_body_count=self.controller.owned_body_count,
            )
            self.trigger.restore = False
            self.trigger.pending = False
            if hasattr(args, "isValidResult"):
                args.isValidResult = False
            try:
                body_before = self.controller.body
                generation_before = self.coordinator.generation_count
                self.tracer.emit(
                    "preview",
                    stage="cached_body_restore_begin",
                    owned_body_count=self.controller.owned_body_count,
                )
                restored = self.controller.restore_if_missing(
                    VolumeMeshBuilder().build
                )
                self.tracer.emit(
                    "preview",
                    stage="cached_body_restore_end",
                    owned_body_count=self.controller.owned_body_count,
                    restored=(
                        restored is not None and restored is not body_before
                    ),
                    core_generation_count_before=generation_before,
                    core_generation_count_after=(
                        self.coordinator.generation_count
                    ),
                )
            except Exception as error:
                self.coordinator.status = (
                    "Preview restore failed: {}".format(error)
                )
                app.log(traceback.format_exc())
            pending = self.coordinator.begin()
            if pending is None:
                _update_preview_status(
                    self.status_input, self.coordinator, app
                )
                return
            _update_preview_status(
                self.status_input, self.coordinator, app
            )
            try:
                completed = []
                self.tracer.emit(
                    "preview",
                    stage="generation_begin",
                    effective_request_identity=pending.identity,
                    owned_body_count=self.controller.owned_body_count,
                )

                def create():
                    insertion = []
                    result, body = execute_tpms_volume(
                        pending.request,
                        VolumeMeshBuilder().build,
                        _body_name(pending.request.tpms_type, True),
                        insertion.append,
                    )
                    completed.append((result, insertion[0]))
                    return body

                self.tracer.emit(
                    "preview",
                    stage="transactional_replacement_begin",
                    effective_request_identity=pending.identity,
                    owned_body_count=self.controller.owned_body_count,
                )
                self.controller.replace_transactionally(create)
                result, insertion_time = completed[0]
                self.controller.remember_snapshot(
                    result.mesh,
                    _body_name(pending.request.tpms_type, True),
                )
                self.coordinator.complete(pending)
                self.tracer.emit(
                    "preview",
                    stage="transactional_replacement_complete",
                    effective_request_identity=pending.identity,
                    owned_body_count=self.controller.owned_body_count,
                    mesh_digest=result.digest,
                )
                try:
                    log_completion(
                        "TPMS Volume Preview", result, insertion_time
                    )
                except Exception:
                    app.log(traceback.format_exc())
            except Exception as error:
                self.coordinator.fail(pending, error)
                self.tracer.emit(
                    "preview",
                    stage="transactional_replacement_failed",
                    effective_request_identity=pending.identity,
                    owned_body_count=self.controller.owned_body_count,
                    error=str(error),
                )
                app.log(traceback.format_exc())
                if pending.manual:
                    ui.messageBox(
                        "Preview failed: {}".format(error),
                        "TPMS Volume Preview",
                    )
            finally:
                self.trigger.pending = bool(
                    self.coordinator.pending is not None
                    and self.coordinator.auto_preview
                )
                _update_preview_status(
                    self.status_input, self.coordinator, app
                )

    class ValidateHandler(adsk.core.ValidateInputsEventHandler):
        def __init__(self, parameter_inputs, bank_state):
            super().__init__()
            self.parameter_inputs = parameter_inputs
            self.bank_state = bank_state

        def notify(self, args):
            try:
                self.bank_state.sync_active_controls(
                    self.parameter_inputs, "validate"
                )
                read_request(
                    self.parameter_inputs,
                    self.bank_state,
                    VolumeExecutionContext.APPLY,
                )
                args.areInputsValid = True
            except Exception:
                args.areInputsValid = False

    class DestroyHandler(adsk.core.CommandEventHandler):
        def __init__(self, retained, controller, coordinator, tracer):
            super().__init__()
            self.retained = retained
            self.controller = controller
            self.coordinator = coordinator
            self.tracer = tracer

        def notify(self, args):
            self.tracer.emit(
                "lifecycle",
                stage="command_destroy_begin",
                owned_body_count=self.controller.owned_body_count,
            )
            self.controller.cleanup()
            self.coordinator.reset()
            self.tracer.emit(
                "lifecycle",
                stage="command_destroy_complete",
                owned_body_count=self.controller.owned_body_count,
            )
            if self.controller in _preview_controllers:
                _preview_controllers.remove(self.controller)
            if self.retained in _command_handler_groups:
                _command_handler_groups.remove(self.retained)

    class CreatedHandler(adsk.core.CommandCreatedEventHandler):
        def notify(self, args):
            command = args.command
            inputs = command.commandInputs
            groups, parameter_inputs = _create_grouped_parameter_inputs(
                inputs, adsk.core, VOLUME_PARAMETER_DEFINITIONS
            )
            bank_state = TPMSParameterBankState.from_definitions(
                VOLUME_PARAMETER_DEFINITIONS
            )
            bank_controls, current_bank_ids = _create_domain_bank_controls(
                groups["domain"].children,
                adsk.core,
                VOLUME_PARAMETER_DEFINITIONS,
                "dimensions",
                1,
                bank_state.dimensions,
            )
            parameter_inputs.update(bank_controls)
            period_definition = next(
                item for item in VOLUME_PARAMETER_DEFINITIONS
                if item.parameter_id == "period"
            )
            parameter_inputs.update(
                _create_parameter_inputs(
                    groups["domain"].children,
                    adsk.core,
                    (period_definition,),
                )
            )
            diagnostic_inputs = _create_domain_diagnostic_inputs(
                groups["domain"].children
            )
            _update_parameter_visibility(
                parameter_inputs, VOLUME_PARAMETER_DEFINITIONS
            )
            _update_domain_diagnostics(
                parameter_inputs,
                diagnostic_inputs,
                VOLUME_PARAMETER_DEFINITIONS,
                bank_state,
            )
            preview_input = inputs.addBoolValueInput(
                PREVIEW_INPUT_ID, "Preview", False, "", False
            )
            preview_input.isEnabled = True
            auto_preview_input = inputs.addBoolValueInput(
                AUTO_PREVIEW_INPUT_ID,
                "Auto Preview",
                True,
                "",
                True,
            )
            trace_input = inputs.addBoolValueInput(
                TRACE_INPUT_ID,
                "TPMS UI Trace",
                True,
                "",
                False,
            )
            status_input = inputs.addTextBoxCommandInput(
                PREVIEW_STATUS_INPUT_ID,
                "Preview Status",
                "Preview ready",
                2,
                True,
            )
            _verify_command_integrity(
                command,
                parameter_inputs,
                diagnostic_inputs,
                preview_input,
                auto_preview_input,
                status_input,
            )
            controller = GyroidVolumePreviewController()
            coordinator = TPMSPreviewCoordinator(
                auto_preview=auto_preview_input.value
            )
            tracer = TPMSUITracer(app.log, enabled=trace_input.value)
            initial_readback = {
                item: parameter_inputs[item].value
                for item in ("width", "depth", "height")
            }
            if initial_readback != bank_state.dimensions:
                raise GyroidVolumeFusionError(
                    "TPMS Domain controls failed initialization validation; "
                    "close and reopen the command. Readback: {}".format(
                        initial_readback
                    )
                )

            def observe_bank_stage(stage, controls, fields):
                domain_definition = next(
                    item
                    for item in VOLUME_PARAMETER_DEFINITIONS
                    if item.parameter_id == "domain_mode"
                )
                selected_mode = _selected_enum_value(
                    controls["domain_mode"], domain_definition
                )
                tracer.stage(
                    stage,
                    bank_state,
                    controls,
                    selected_mode,
                    **fields
                )

            bank_state.set_observer(observe_bank_stage)
            trigger = Trigger()
            retained = []
            execute = ExecuteHandler(
                parameter_inputs,
                bank_state,
                controller,
                coordinator,
                status_input,
            )
            changed = InputChangedHandler(
                parameter_inputs,
                groups,
                groups["domain"].children,
                adsk.core,
                current_bank_ids,
                1,
                diagnostic_inputs,
                preview_input,
                auto_preview_input,
                status_input,
                coordinator,
                bank_state,
                tracer,
                trace_input,
                trigger,
            )
            preview = PreviewHandler(
                controller, coordinator, status_input, tracer, trigger
            )
            validate = ValidateHandler(parameter_inputs, bank_state)
            destroy = DestroyHandler(
                retained, controller, coordinator, tracer
            )
            command.execute.add(execute)
            command.inputChanged.add(changed)
            command.executePreview.add(preview)
            command.validateInputs.add(validate)
            command.destroy.add(destroy)
            retained.extend((execute, changed, preview, validate, destroy))
            _preview_controllers.append(controller)
            _command_handler_groups.append(retained)
            try:
                initial_request = read_request(
                    parameter_inputs,
                    bank_state,
                    VolumeExecutionContext.PREVIEW,
                )
                coordinator.request(initial_request)
                trigger.pending = bool(coordinator.auto_preview)
                trigger.restore = True
                coordinator.status = "Initial Preview pending"
                _update_preview_status(status_input, coordinator, app)
            except Exception as error:
                coordinator.mark_invalid(str(error))
                _update_preview_status(status_input, coordinator, app)

    definition = ui.commandDefinitions.itemById(COMMAND_ID)
    if definition is None:
        definition = ui.commandDefinitions.addButtonDefinition(
            COMMAND_ID, COMMAND_NAME, COMMAND_DESCRIPTION
        )
    if definition is None:
        raise GyroidVolumeFusionError(
            "Fusion failed to create the Gyroid Volume command"
        )
    workspace = ui.workspaces.itemById(WORKSPACE_ID)
    if workspace is None:
        raise GyroidVolumeFusionError(
            "Fusion Design workspace is unavailable"
        )
    panel = _panel(ui, workspace)
    if panel is None:
        raise GyroidVolumeFusionError(
            "Fusion Add-Ins panel is unavailable"
        )
    control = panel.controls.itemById(COMMAND_ID)
    if control is None:
        control = panel.controls.addCommand(definition)
    if control is None:
        raise GyroidVolumeFusionError(
            "Fusion failed to add the Gyroid Volume control"
        )
    control.isPromotedByDefault = True
    control.isPromoted = True
    handler = CreatedHandler()
    definition.commandCreated.add(handler)
    _handlers.append(handler)
    _started = True
    app.log("Gyroid Volume startup completed")


def stop(context=None):
    import adsk.core  # type: ignore[import-not-found]

    global _started
    for controller in tuple(_preview_controllers):
        controller.cleanup()
    _preview_controllers.clear()
    app = adsk.core.Application.get()
    ui = app.userInterface if app else None
    if ui is not None:
        workspace = ui.workspaces.itemById(WORKSPACE_ID)
        panel = _panel(ui, workspace) if workspace else None
        _delete_command(ui, panel)
    _handlers.clear()
    _command_handler_groups.clear()
    _started = False
