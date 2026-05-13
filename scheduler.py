from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Set, Tuple, Optional, FrozenSet

from models import ProjectTemplate, Activity, Assignment, Placement, SlotKey


@dataclass
class ScheduleResult:
    assignments: List[Assignment]
    unscheduled: List[Tuple[Activity, str]]


def generate_schedule(
    template: ProjectTemplate,
    activities: List[Activity],
    availability: Dict[int, Set[SlotKey]],
    docentes_ids: Optional[Set[int]] = None,
    max_blocks_per_docente: Optional[int] = None,
) -> ScheduleResult:
    """
    - Respeta disponibilidad (si el recurso está en availability)
    - No cruza recursos (docente / aula / salón)
    - Opcional: límite de bloques por docente
    """

    days_sorted = sorted(template.days)
    blocks = sorted(template.blocks, key=lambda b: b.index)

    assignments: List[Assignment] = []
    unscheduled: List[Tuple[Activity, str]] = []

    # (día,bloque) -> recursos ocupados
    slot_resources: Dict[SlotKey, Set[int]] = {}

    # conteo de carga por docente (en bloques)
    docente_load: Dict[int, int] = {}

    docentes_ids = docentes_ids or set()
    enforce_max = (max_blocks_per_docente is not None and max_blocks_per_docente >= 0 and len(docentes_ids) > 0)

    def can_place(act: Activity, day: int, start_block_index: int) -> bool:
        duration = act.duration_blocks
        required = act.required_resource_ids

        if start_block_index + duration > len(blocks):
            return False

        block_idxs = range(start_block_index, start_block_index + duration)

        # Conflictos de recursos
        for bi in block_idxs:
            used = slot_resources.get((day, bi), set())
            if used & required:
                return False

        # Disponibilidad (si está en availability, se respeta)
        for rid in required:
            allowed = availability.get(rid)
            if allowed is None:
                continue
            for bi in block_idxs:
                if (day, bi) not in allowed:
                    return False

        # Límite por docente (si aplica)
        if enforce_max:
            for did in (required & docentes_ids):
                current = docente_load.get(did, 0)
                if current + duration > max_blocks_per_docente:
                    return False

        return True

    def place(act: Activity, session_no: int, day: int, start_block_index: int):
        required = act.required_resource_ids
        duration = act.duration_blocks

        for bi in range(start_block_index, start_block_index + duration):
            slot_resources.setdefault((day, bi), set()).update(required)

        if enforce_max:
            for did in (required & docentes_ids):
                docente_load[did] = docente_load.get(did, 0) + duration

        assignments.append(
            Assignment(
                activity_id=act.id,
                session_no=session_no,
                placement=Placement(day=day, start_block_index=start_block_index),
            )
        )

    # Mejor: asignar primero lo más difícil
    activities_sorted = sorted(
        activities,
        key=lambda a: (a.sessions_per_week, a.duration_blocks, len(a.required_resource_ids)),
        reverse=True,
    )

    for act in activities_sorted:
        for s in range(act.sessions_per_week):
            placed = False

            for day in days_sorted:
                for start_index in range(len(blocks)):
                    if can_place(act, day, start_index):
                        place(act, s + 1, day, start_index)
                        placed = True
                        break
                if placed:
                    break

            if not placed:
                reason = "No hay hueco disponible respetando recursos y disponibilidad."
                if enforce_max:
                    reason += " (También puede influir el límite de bloques por docente.)"
                unscheduled.append((act, reason))

    return ScheduleResult(assignments, unscheduled)
