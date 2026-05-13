from __future__ import annotations
from typing import List, Optional, Callable
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, Border, Side, PatternFill
from openpyxl.utils import get_column_letter
from models import ProjectTemplate, Activity, Assignment, Resource
import random

DAY_NAMES = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sa", "Do"]

thin = Side(style="thin")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
CENTER_TOP = Alignment(horizontal="center", vertical="top", wrap_text=True)


def fmt(mins: int) -> str:
    return f"{mins//60:02d}:{mins%60:02d}"


def cell_text(act: Activity) -> str:
    parts = []

    if act.room_text.strip():
        parts.append(act.room_text.strip())

    parts.append(act.title.strip())

    if act.teacher_text.strip():
        parts.append(act.teacher_text.strip())

    return "\n".join(parts)


def export_todos_en_excel(
    path: str,
    template: ProjectTemplate,
    activities: List[Activity],
    assignments: List[Assignment],
    resources: Optional[List[Resource]] = None,
    filter_kind: Optional[str] = None,
    filter_id: Optional[int] = None,
    titulo: Optional[str] = None,
    callback_progreso: Optional[Callable[[int], None]] = None,
):

    if resources is None:
        resources = []

    id_to_kind = {r.id: r.kind for r in resources}

    wb = Workbook()
    wb.remove(wb.active)

    # 📌 asignaciones agrupadas
    assignments_by_act = {}

    for asg in assignments:
        assignments_by_act.setdefault(asg.activity_id, []).append(asg)

    # 🎨 colores por actividad
    activity_colors = {}

    def get_color(act: Activity):

        key = act.id

        if key not in activity_colors:
            activity_colors[key] = "%06x" % random.randint(0x33AAAA, 0xDDDDFF)

        return activity_colors[key]

    # 📌 recursos a exportar
    recursos: List[tuple[str, int]] = []

    if filter_kind and filter_id:

        recursos.append((f"{filter_kind.capitalize()} {filter_id}", filter_id))

    elif filter_kind:

        for rid, kind in id_to_kind.items():

            if kind == filter_kind:
                recursos.append((f"{filter_kind.capitalize()} {rid}", rid))

    else:

        for rid, kind in id_to_kind.items():
            recursos.append((f"{kind.capitalize()} {rid}", rid))

    total_actividades = len(activities)
    actividades_procesadas = 0

    # ---------------- HOJAS ----------------
    for nombre, rid in recursos:

        ws = wb.create_sheet(title=str(nombre))

        ws.column_dimensions["A"].width = 8
        n_blocks = len(template.blocks)

        for c in range(2, 2 + n_blocks):
            ws.column_dimensions[get_column_letter(c)].width = 20

        # ---------------- TITULO ----------------
        if titulo:

            ws.merge_cells(
                start_row=1,
                start_column=1,
                end_row=1,
                end_column=1 + n_blocks
            )

            cell = ws.cell(row=1, column=1, value=titulo)

            cell.font = Font(bold=True, size=14)
            cell.alignment = CENTER

            start_row_headers = 2

        else:

            start_row_headers = 1

        ws.row_dimensions[start_row_headers].height = 24
        ws.row_dimensions[start_row_headers + 1].height = 18

        # ---------------- HEADER ----------------
        for i, b in enumerate(template.blocks):

            cell = ws.cell(
                row=start_row_headers,
                column=2 + i,
                value=b.code
            )

            cell.font = Font(bold=True, size=12)
            cell.alignment = CENTER
            cell.border = BORDER

        for i, b in enumerate(template.blocks):

            cell = ws.cell(
                row=start_row_headers + 1,
                column=2 + i,
                value=f"{fmt(b.start_min)}-{fmt(b.end_min)}"
            )

            cell.font = Font(size=10)
            cell.alignment = CENTER
            cell.border = BORDER

        # ---------------- GRID ----------------
        start_row = start_row_headers + 2
        days_sorted = sorted(template.days)

        for r, day in enumerate(days_sorted):

            row = start_row + r

            dcell = ws.cell(row=row, column=1, value=DAY_NAMES[day])

            dcell.font = Font(bold=True, size=12)
            dcell.alignment = CENTER
            dcell.border = BORDER

            ws.row_dimensions[row].height = 80

            for i in range(n_blocks):

                c = ws.cell(row=row, column=2 + i, value="")

                c.alignment = CENTER_TOP
                c.border = BORDER

        # ---------------- ASIGNACIONES ----------------
        for a in activities:

            # filtros
            if filter_id and filter_id not in a.required_resource_ids:
                continue

            elif filter_kind and not any(
                id_to_kind.get(rid) == filter_kind
                for rid in a.required_resource_ids
            ):
                continue

            # 🎨 color
            color = get_color(a)

            fill = PatternFill(
                start_color=color,
                end_color=color,
                fill_type="solid"
            )

            for asg in assignments_by_act.get(a.id, []):

                day = asg.placement.day
                start_idx = asg.placement.start_block_index
                end_idx = start_idx + a.duration_blocks - 1

                if day not in template.days or end_idx >= n_blocks:
                    continue

                row = start_row + days_sorted.index(day)

                c1 = 2 + start_idx
                c2 = 2 + end_idx

                if c2 > c1:

                    ws.merge_cells(
                        start_row=row,
                        start_column=c1,
                        end_row=row,
                        end_column=c2
                    )

                cell = ws.cell(
                    row=row,
                    column=c1,
                    value=cell_text(a)
                )

                cell.font = Font(
                    bold=True,
                    size=11,
                    color="FFFFFF"
                )

                cell.alignment = CENTER
                cell.border = BORDER
                cell.fill = fill

                for c in range(c1, c2 + 1):
                    ws.cell(row=row, column=c).border = BORDER

            # 📊 progreso
            actividades_procesadas += 1

            if callback_progreso and total_actividades > 0:

                porcentaje = int(
                    (actividades_procesadas / total_actividades) * 100
                )

                callback_progreso(porcentaje)

    # 💾 guardar archivo
    wb.save(path)

    # ✅ asegurar 100%
    if callback_progreso:
        callback_progreso(100)