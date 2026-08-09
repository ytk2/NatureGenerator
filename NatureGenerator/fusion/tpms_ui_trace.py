"""Opt-in, Fusion-independent diagnostic records for TPMS UI events."""

from dataclasses import asdict, is_dataclass
import json
from typing import Callable, Mapping, Optional


TRACE_PREFIX = "TPMS_UI_TRACE"


def _value(value):
    if is_dataclass(value):
        return {
            key: _value(item)
            for key, item in asdict(value).items()
        }
    if isinstance(value, dict):
        return {
            str(key): _value(item)
            for key, item in sorted(value.items())
        }
    if isinstance(value, (tuple, list)):
        return [_value(item) for item in value]
    enum_value = getattr(value, "value", None)
    if isinstance(enum_value, (str, int, float, bool)):
        return enum_value
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


class TPMSUITracer:
    """Emit deterministic JSON records to an injected Fusion log sink."""

    def __init__(
        self,
        sink: Callable[[str], None],
        enabled: bool = False,
    ) -> None:
        self._sink = sink
        self.enabled = bool(enabled)
        self._sequence = 0

    @property
    def sequence(self) -> int:
        return self._sequence

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)

    def emit(self, record_type: str, **fields) -> Optional[int]:
        if not self.enabled:
            return None
        self._sequence += 1
        record = {
            "seq": self._sequence,
            "type": record_type,
        }
        record.update(fields)
        payload = json.dumps(
            _value(record),
            sort_keys=True,
            separators=(",", ":"),
        )
        self._sink("{} {}".format(TRACE_PREFIX, payload))
        return self._sequence

    def state_fields(
        self,
        bank_state,
        controls: Mapping[str, object],
        domain_mode: Optional[str],
    ):
        dimensions, cell_counts = bank_state.values
        return {
            "dropdown_mode": domain_mode,
            "state_active_mode": bank_state.active_mode,
            "guard_depth": int(bank_state.restoring),
            "dimensions_bank": dict(dimensions),
            "cell_count_bank": dict(cell_counts),
            "live_dimensions": {
                item: (
                    controls[item].value if item in controls else None
                )
                for item in ("width", "depth", "height")
            },
            "live_cell_counts": {
                item: (
                    controls[item].value if item in controls else None
                )
                for item in ("cells_x", "cells_y", "cells_z")
            },
        }

    def stage(
        self,
        stage: str,
        bank_state,
        controls: Mapping[str, object],
        domain_mode: Optional[str],
        **fields
    ) -> Optional[int]:
        state = self.state_fields(bank_state, controls, domain_mode)
        state.update(fields)
        return self.emit("stage", stage=stage, **state)
