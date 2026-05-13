from __future__ import annotations

import sys
import time
from typing import List, Dict, Set, Optional

from PySide6.QtCore import Qt, QThread, Signal, QSettings
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QSpinBox, QTableWidget,
    QTableWidgetItem, QMessageBox, QFileDialog, QGroupBox, QSplitter,
    QHeaderView, QDialog, QProgressBar, QCheckBox  # 👈 Agregar QCheckBox
)

# Proyecto
from models import ProjectTemplate, Block, Resource, Activity, Assignment, Placement, SlotKey
from scheduler import generate_schedule, ScheduleResult
from export_excel import export_todos_en_excel as export_malla_xlsx, cell_text

DAY_NAMES = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sa", "Do"]

def fmt(mins: int) -> str:
    return f"{mins//60:02d}:{mins%60:02d}"


def parse_hhmm(s: str) -> int:
    s = s.strip()
    hh, mm = s.split(":")
    hh_i = int(hh)
    mm_i = int(mm)
    if not (0 <= hh_i <= 23 and 0 <= mm_i <= 59):
        raise ValueError("Hora inválida")
    return hh_i * 60 + mm_i


def _segment_letter(start_min: int) -> str:
    hh = start_min // 60
    if hh < 12:
        return "M"
    if hh < 18:
        return "T"
    return "N"


def build_blocks_educativo(
    start_min: int,
    end_min: int,
    session_min: int,
    recess_after: int,
    recess_min: int,
) -> List[Block]:
    if end_min <= start_min:
        raise ValueError("Salida debe ser mayor que entrada.")
    if session_min < 20:
        raise ValueError("Duración de sesión muy baja.")
    if recess_after < 0:
        recess_after = 0
    if recess_min < 0:
        recess_min = 0

    blocks: List[Block] = []
    t = start_min
    idx = 0

    counters: Dict[str, int] = {"M": 0, "T": 0, "N": 0}
    session_count = 0

    while t + session_min <= end_min:
        seg = _segment_letter(t)
        counters[seg] += 1
        code = f"{seg}{counters[seg]}"
        blocks.append(Block(code=code, start_min=t, end_min=t + session_min, index=idx))
        t += session_min
        idx += 1
        session_count += 1

        if recess_after > 0 and session_count == recess_after:
            t += recess_min

    return blocks


def default_template_educativo() -> ProjectTemplate:
    blocks = build_blocks_educativo(
        start_min=parse_hhmm("07:30"),
        end_min=parse_hhmm("13:15"),
        session_min=45,
        recess_after=3,
        recess_min=20,
    )
    return ProjectTemplate(name="Horario educativo", days=frozenset([0, 1, 2, 3, 4]), blocks=blocks)

class ProgressDialog(QDialog):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Exportando horario")
        self.setFixedSize(300, 100)
        
        # 🎨 Tema oscuro para el diálogo de progreso
        self.setStyleSheet("""
            QDialog {
                background-color: #2d2d2d;
                color: #ffffff;
            }
            QLabel {
                color: #ffffff;
                font-size: 12px;
            }
            QProgressBar {
                background-color: #1e1e1e;
                color: #ffffff;
                border: 1px solid #3d3d3d;
                border-radius: 3px;
                text-align: center;
            }
            QProgressBar::chunk {
                background-color: #4caf50;
                border-radius: 3px;
            }
        """)

        layout = QVBoxLayout(self)

        self.label = QLabel("Exportando, por favor espere...")
        layout.addWidget(self.label)

        self.bar = QProgressBar()
        self.bar.setValue(0)
        layout.addWidget(self.bar)

    def set_progress(self, value):
        self.bar.setValue(value)


class ExportWorker(QThread):

    progreso = Signal(int)
    terminado = Signal()

    def __init__(
        self,
        path,
        template,
        activities,
        assignments,
        resources,
        filter_kind,
        filter_id,
        titulo
    ):
        super().__init__()

        self.path = path
        self.template = template
        self.activities = activities
        self.assignments = assignments
        self.resources = resources
        self.filter_kind = filter_kind
        self.filter_id = filter_id
        self.titulo = titulo

    def run(self):

        start = time.time()

        from export_excel import export_todos_en_excel

        export_todos_en_excel(
            path=self.path,
            template=self.template,
            activities=self.activities,
            assignments=self.assignments,
            resources=self.resources,
            filter_kind=self.filter_kind,
            filter_id=self.filter_id,
            titulo=self.titulo,
            callback_progreso=self.progreso.emit
        )

    # ⏱️ mínimo 5 segundos visuales
        elapsed = time.time() - start

        if elapsed < 5:
            time.sleep(5 - elapsed)

        self.progreso.emit(100)
        self.terminado.emit()


# ========================================================
# Dialogo para editar disponibilidad de un docente
# ========================================================
class DisponibilidadDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        template: ProjectTemplate,
        current: Set[SlotKey],
        docente_name: str,

    ):
        super().__init__(parent)
        self.setWindowTitle(f"Disponibilidad de {docente_name}")

        self.template = template
        self.current = set(current)

        layout = QVBoxLayout(self)

        days_sorted = sorted(template.days)
        blocks = sorted(template.blocks, key=lambda b: b.index)

        self.tbl = QTableWidget(len(blocks), len(days_sorted))
        self.tbl.setHorizontalHeaderLabels([DAY_NAMES[d] for d in days_sorted])
        self.tbl.setVerticalHeaderLabels(
            [f"{b.code}\n{fmt(b.start_min)}-{fmt(b.end_min)}" for b in blocks]
        )

        layout.addWidget(QLabel(f"Marca los bloques donde {docente_name} puede trabajar."))

        for r, b in enumerate(blocks):
            for c, day in enumerate(days_sorted):
                item = QTableWidgetItem()
                item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)

                key = (day, b.index)
                item.setCheckState(Qt.Checked if key in self.current else Qt.Unchecked)
                self.tbl.setItem(r, c, item)

        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl.verticalHeader().setDefaultSectionSize(40)

        layout.addWidget(self.tbl)

        btns = QHBoxLayout()
        btn_ok = QPushButton("Guardar")
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_ok)

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        layout.addLayout(btns)

    def selected_slots(self) -> Set[SlotKey]:
        result: Set[SlotKey] = set()
        days_sorted = sorted(self.template.days)
        blocks = sorted(self.template.blocks, key=lambda b: b.index)

        for r, b in enumerate(blocks):
            for c, day in enumerate(days_sorted):
                item = self.tbl.item(r, c)
                if item and item.checkState() == Qt.Checked:
                    result.add((day, b.index))
        return result

class WelcomeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.setWindowTitle("🎓 Bienvenido al Generador de Horarios")
        self.setMinimumWidth(550)
        self.setMinimumHeight(450)
        
        # 🎨 TEMA OSCURO para todo el diálogo
        self.setStyleSheet("""
            QDialog {
                background-color: #1e1e1e;
                color: #ffffff;
            }
            QLabel {
                color: #ffffff;
            }
            QCheckBox {
                color: #ffffff;
                spacing: 5px;
            }
            QPushButton {
                background-color: #0d7377;
                color: #ffffff;
                border: none;
                padding: 8px;
                border-radius: 5px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #0a5a5e;
            }
        """)
        
        layout = QVBoxLayout(self)
        
        # Título
        title = QLabel("📋 GUÍA RÁPIDA - 6 PASOS")
        title.setStyleSheet("font-size: 16px; font-weight: bold; margin: 10px; color: #ffffff;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # Pasos
        pasos = QVBoxLayout()
        
        # 👇 PASO 0 - AHORA OSCURO
        paso0 = QLabel("⚙️ PASO 0: CONFIGURA EL HORARIO DE TU INSTITUCIÓN\n"
                      "   • Antes de todo, ajusta los horarios en la parte inferior derecha\n"
                      "   • Modifica: Hora de entrada, salida, duración de sesión, recesos\n"
                      "   • Presiona 'Aplicar tiempos' para guardar los cambios")
        paso0.setWordWrap(True)
        paso0.setStyleSheet("margin: 5px; padding: 8px; background-color: #2d2d2d; border-radius: 5px; color: #ffffff;")
        
        paso1 = QLabel("1️⃣  Agrega RECURSOS (Docentes, Aulas, Salones)\n"
                      "   • Ve a las pestañas correspondientes\n"
                      "   • Escribe el nombre y presiona 'Agregar'")
        paso1.setWordWrap(True)
        paso1.setStyleSheet("margin: 5px; padding: 5px; color: #ffffff;")
        
        paso2 = QLabel("2️⃣  Configura la DISPONIBILIDAD de docentes\n"
                      "   • Selecciona un docente en la tabla\n"
                      "   • Presiona 'Disponibilidad docente'\n"
                      "   • Marca los bloques horarios donde puede trabajar")
        paso2.setWordWrap(True)
        paso2.setStyleSheet("margin: 5px; padding: 5px; color: #ffffff;")
        
        paso3 = QLabel("3️⃣  Agrega ACTIVIDADES (clases/cursos)\n"
                      "   • Completa el formulario (nombre, salón, aula, docente)\n"
                      "   • Elige duración y sesiones por semana\n"
                      "   • Al guardar, podrás COLOCAR MANUALMENTE los horarios")
        paso3.setWordWrap(True)
        paso3.setStyleSheet("margin: 5px; padding: 5px; color: #ffffff;")
        
        paso4 = QLabel("4️⃣  COLOCA MANUALMENTE las sesiones\n"
                      "   • Haz click en los espacios VERDES (válidos)\n"
                      "   • Completa todas las sesiones requeridas\n"
                      "   • Presiona 'Guardar colocación'")
        paso4.setWordWrap(True)
        paso4.setStyleSheet("margin: 5px; padding: 5px; color: #ffffff;")
        
        paso5 = QLabel("5️⃣  EXPORTA a Excel\n"
                      "   • Selecciona 'Docente', 'Aula' o 'Clase'\n"
                      "   • Elige un recurso específico\n"
                      "   • Presiona 'Exportar Excel'")
        paso5.setWordWrap(True)
        paso5.setStyleSheet("margin: 5px; padding: 5px; color: #ffffff;")
        
        pasos.addWidget(paso0)
        pasos.addWidget(paso1)
        pasos.addWidget(paso2)
        pasos.addWidget(paso3)
        pasos.addWidget(paso4)
        pasos.addWidget(paso5)
        
        layout.addLayout(pasos)
        
        # 👇 CONSEJOS - AHORA OSCURO
        consejos = QLabel("💡 CONSEJOS:\n"
                         "• Usa 'Actualizar horario (auto)' para generar horarios automáticamente\n"
                         "• Puedes eliminar actividades haciendo clic en la tabla del horario\n"
                         "• Ajusta los horarios ANTES de crear actividades")
        consejos.setStyleSheet("background-color: #2d2d2d; padding: 8px; margin: 10px; border-radius: 5px; color: #ffffff;")
        consejos.setWordWrap(True)
        layout.addWidget(consejos)
        
        # Checkbox
        self.chk_no_mostrar = QCheckBox("No mostrar esta guía nuevamente")
        layout.addWidget(self.chk_no_mostrar)
        
        # Botón
        btn_cerrar = QPushButton("¡Entendido! Comenzar")
        btn_cerrar.clicked.connect(self.accept)
        layout.addWidget(btn_cerrar)
    
    def showEvent(self, event):
        """Centrar el diálogo cuando se muestra"""
        super().showEvent(event)
        if self.parent():
            parent_geo = self.parent().geometry()
            x = parent_geo.x() + (parent_geo.width() - self.width()) // 2
            y = parent_geo.y() + (parent_geo.height() - self.height()) // 2
            self.move(x, y)
    
    def no_mostrar_nuevamente(self) -> bool:
        return self.chk_no_mostrar.isChecked()

# ========================================================
# Ventana principal
# ========================================================
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Generador de Horarios - Educativo (Actualizar)")

        self.template = default_template_educativo()

        self.resources: List[Resource] = []
        self.activities: List[Activity] = []
        self.assignments: List[Assignment] = []
        self.availability: Dict[int, Set[SlotKey]] = {}


        self._rid = 1
        self._aid = 1

        # ---- Modo colocación manual con GUARDAR/CANCELAR ----
        self.pending_activity_id: Optional[int] = None
        self.pending_total_sessions: int = 0
        self.pending_next_session_no: int = 1
        self.pending_temp_assignments: List[Assignment] = []



        root = QVBoxLayout(self)

        # ---- Top bar ----
        top = QHBoxLayout()
        self.lbl_info = QLabel("✅ Agrega recursos/actividades → Disponibilidad → Selecciona (verde) → Guardar.")
        top.addWidget(self.lbl_info, 1)

        self.btn_actualizar = QPushButton("Actualizar horario (auto)")
        self.btn_actualizar.clicked.connect(self.actualizar_horario)
        top.addWidget(self.btn_actualizar)

        self.btn_exportar = QPushButton("Exportar Excel (vista)")
        self.btn_exportar.clicked.connect(self.exportar)
        top.addWidget(self.btn_exportar)

        root.addLayout(top)
        # ---- Barra de progreso (EXPORTACIÓN) ----
        self.progressBar = QProgressBar()
        self.progressBar.setValue(0)
        self.progressBar.setVisible(False)

        root.addWidget(self.progressBar)

        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, 1)

        # ======================================================
        # LEFT PANEL — RECURSOS & ACTIVIDADES
        # ======================================================
        from PySide6.QtWidgets import QTabWidget

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)

        # ---- Tabs para recursos ----
        self.tabs_resources = QTabWidget()
        left_layout.addWidget(self.tabs_resources, 4)

        # ---------- TAB Docentes ----------
        tab_docentes = QWidget()
        tab_docentes_layout = QVBoxLayout(tab_docentes)

        # Formulario agregar docente
        form_doc = QFormLayout()
        self.in_res_name_doc = QLineEdit()
        form_doc.addRow("Nombre:", self.in_res_name_doc)
        tab_docentes_layout.addLayout(form_doc)

        btn_row_doc = QHBoxLayout()
        self.btn_add_doc = QPushButton("Agregar docente")
        self.btn_add_doc.clicked.connect(lambda: self.add_resource(kind="docente"))
        btn_row_doc.addWidget(self.btn_add_doc)

        self.btn_del_doc = QPushButton("Eliminar docente")
        self.btn_del_doc.clicked.connect(lambda: self.delete_resource(kind="docente"))
        btn_row_doc.addWidget(self.btn_del_doc)

        self.btn_disp_docente = QPushButton("Disponibilidad docente")
        self.btn_disp_docente.clicked.connect(self.editar_disponibilidad_docente)
        btn_row_doc.addWidget(self.btn_disp_docente)

        tab_docentes_layout.addLayout(btn_row_doc)

        # Tabla docentes
        self.tbl_docentes = QTableWidget(0, 2)
        self.tbl_docentes.setHorizontalHeaderLabels(["ID", "Nombre"])
        self.tbl_docentes.horizontalHeader().setStretchLastSection(True)
        self.tbl_docentes.setSelectionBehavior(QTableWidget.SelectRows)
        tab_docentes_layout.addWidget(self.tbl_docentes, 1)

        tab_docentes.setLayout(tab_docentes_layout)
        self.tabs_resources.addTab(tab_docentes, "Docentes")

        # ---------- TAB Aulas ----------
        tab_aulas = QWidget()
        tab_aulas_layout = QVBoxLayout(tab_aulas)

        form_aula = QFormLayout()
        self.in_res_name_aula = QLineEdit()
        form_aula.addRow("Nombre:", self.in_res_name_aula)
        tab_aulas_layout.addLayout(form_aula)

        btn_row_aula = QHBoxLayout()
        self.btn_add_aula = QPushButton("Agregar aula")
        self.btn_add_aula.clicked.connect(lambda: self.add_resource(kind="aula"))
        btn_row_aula.addWidget(self.btn_add_aula)

        self.btn_del_aula = QPushButton("Eliminar aula")
        self.btn_del_aula.clicked.connect(lambda: self.delete_resource(kind="aula"))
        btn_row_aula.addWidget(self.btn_del_aula)

        tab_aulas_layout.addLayout(btn_row_aula)

        self.tbl_aulas = QTableWidget(0, 2)
        self.tbl_aulas.setHorizontalHeaderLabels(["ID", "Nombre"])
        self.tbl_aulas.horizontalHeader().setStretchLastSection(True)
        self.tbl_aulas.setSelectionBehavior(QTableWidget.SelectRows)
        tab_aulas_layout.addWidget(self.tbl_aulas, 1)

        tab_aulas.setLayout(tab_aulas_layout)
        self.tabs_resources.addTab(tab_aulas, "Aulas")

        # ---------- TAB Salones ----------
        tab_salones = QWidget()
        tab_salones_layout = QVBoxLayout(tab_salones)

        form_salon = QFormLayout()
        self.in_res_name_salon = QLineEdit()
        form_salon.addRow("Nombre:", self.in_res_name_salon)
        tab_salones_layout.addLayout(form_salon)

        btn_row_salon = QHBoxLayout()
        self.btn_add_salon = QPushButton("Agregar salón")
        self.btn_add_salon.clicked.connect(lambda: self.add_resource(kind="salon"))
        btn_row_salon.addWidget(self.btn_add_salon)

        self.btn_del_salon = QPushButton("Eliminar salón")
        self.btn_del_salon.clicked.connect(lambda: self.delete_resource(kind="salon"))
        btn_row_salon.addWidget(self.btn_del_salon)

        tab_salones_layout.addLayout(btn_row_salon)

        self.tbl_salones = QTableWidget(0, 2)
        self.tbl_salones.setHorizontalHeaderLabels(["ID", "Nombre"])
        self.tbl_salones.horizontalHeader().setStretchLastSection(True)
        self.tbl_salones.setSelectionBehavior(QTableWidget.SelectRows)
        tab_salones_layout.addWidget(self.tbl_salones, 1)

        tab_salones.setLayout(tab_salones_layout)
        self.tabs_resources.addTab(tab_salones, "Salones")

        # ---------------------
        # Actividades
        # ---------------------
        act_box = QGroupBox("Actividades (clases)")
        act_layout = QVBoxLayout(act_box)

        form_act = QFormLayout()
        self.in_title = QLineEdit()

        self.in_duration = QSpinBox()
        self.in_duration.setRange(1, 8)
        self.in_duration.setValue(1)

        self.in_sessions = QSpinBox()
        self.in_sessions.setRange(1, 30)
        self.in_sessions.setValue(2)

        self.cb_salon = QComboBox()
        self.cb_aula = QComboBox()
        self.cb_docente = QComboBox()

        form_act.addRow("Curso / actividad:", self.in_title)
        form_act.addRow("Salón / Clase:", self.cb_salon)
        form_act.addRow("Aula:", self.cb_aula)
        form_act.addRow("Docente:", self.cb_docente)
        form_act.addRow("Duración (bloques):", self.in_duration)
        form_act.addRow("Sesiones/semana:", self.in_sessions)
        act_layout.addLayout(form_act)

        btn_row_act = QHBoxLayout()
        self.btn_add_act = QPushButton("Agregar actividad (elegir horarios)")
        self.btn_add_act.clicked.connect(self.add_activity)
        btn_row_act.addWidget(self.btn_add_act)

        self.btn_del_act = QPushButton("Eliminar actividad")
        self.btn_del_act.clicked.connect(self.delete_activity)
        btn_row_act.addWidget(self.btn_del_act)

        act_layout.addLayout(btn_row_act)

        self.tbl_activities = QTableWidget(0, 7)
        self.tbl_activities.setHorizontalHeaderLabels(
                    ["ID", "Curso", "Salón", "Aula", "Docente", "Dur(b)", "Ses/sem"]
                )
        self.tbl_activities.horizontalHeader().setStretchLastSection(True)
        act_layout.addWidget(self.tbl_activities, 1)

        left_layout.addWidget(act_box, 6)
        splitter.addWidget(left)

        # ======================================================
        # RIGHT PANEL — VISTA PREVIA + CONFIG
        # ======================================================
        right = QWidget()
        right_layout = QVBoxLayout(right)

        # ---- Botones Guardar/Cancelar SOLO cuando toca ----
        place_bar = QHBoxLayout()
        self.btn_place_save = QPushButton("Guardar colocación")
        self.btn_place_cancel = QPushButton("Cancelar")

        self.btn_place_save.setVisible(False)
        self.btn_place_cancel.setVisible(False)
        self.btn_place_save.setEnabled(False)

        self.btn_place_save.clicked.connect(self.save_pending_placements)
        self.btn_place_cancel.clicked.connect(self.cancel_pending_placements)

        place_bar.addStretch(1)
        place_bar.addWidget(self.btn_place_save)
        place_bar.addWidget(self.btn_place_cancel)
        right_layout.addLayout(place_bar)

        view_bar = QHBoxLayout()
        self.lbl_view_title = QLabel("Horario: (Todo)")
        self.lbl_view_title.setStyleSheet("font-weight: 700;")
        view_bar.addWidget(self.lbl_view_title, 1)

        view_bar.addWidget(QLabel("Ver horario:"))
        self.cb_view_type = QComboBox()
        self.cb_view_type.addItems(["Todo", "Docente", "Aula", "Clase"])
        self.cb_view_type.currentIndexChanged.connect(self.refresh_view_selector)
        view_bar.addWidget(self.cb_view_type)

        self.cb_view_target = QComboBox()
        self.cb_view_target.currentIndexChanged.connect(self.render_preview)
        view_bar.addWidget(self.cb_view_target)

        right_layout.addLayout(view_bar)

        self.preview = QTableWidget(0, 0)
        self.rebuild_preview_headers()
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.preview.verticalHeader().setDefaultSectionSize(55)
        self.preview.cellClicked.connect(self.on_preview_click)
        right_layout.addWidget(self.preview, 1)

        # -------- CONFIG --------
        cfg_box = QGroupBox("Configuración del horario (educativo)")
        cfg_layout = QVBoxLayout(cfg_box)
        form_cfg = QFormLayout()

        self.cb_nivel = QComboBox()
        self.cb_nivel.addItems([ "Secundaria", "Universidad"])

        self.in_entrada = QLineEdit("07:30")
        self.in_salida = QLineEdit("13:15")

        self.sp_sesion_min = QSpinBox()
        self.sp_sesion_min.setRange(30, 90)
        self.sp_sesion_min.setValue(45)

        self.sp_receso_despues = QSpinBox()
        self.sp_receso_despues.setRange(0, 20)
        self.sp_receso_despues.setValue(3)

        self.sp_receso_min = QSpinBox()
        self.sp_receso_min.setRange(0, 60)
        self.sp_receso_min.setValue(20)

        form_cfg.addRow("Nivel:", self.cb_nivel)
        form_cfg.addRow("Hora de entrada:", self.in_entrada)
        form_cfg.addRow("Hora de salida:", self.in_salida)
        form_cfg.addRow("Duración sesión (min):", self.sp_sesion_min)
        form_cfg.addRow("Receso después de sesión #:", self.sp_receso_despues)
        form_cfg.addRow("Duración receso (min):", self.sp_receso_min)
        cfg_layout.addLayout(form_cfg)

        btn_apply = QPushButton("Aplicar tiempos")
        btn_apply.clicked.connect(self.aplicar_tiempos)
        cfg_layout.addWidget(btn_apply)

        right_layout.addWidget(cfg_box)
        splitter.addWidget(right)

        self.seed_demo()
        self.refresh_dropdowns()
        self.refresh_view_selector()
        self.clear_preview()
        

    # ======================================================
    # Helpers
    # ======================================================
    def _resources_by_kind(self, kind: str) -> List[Resource]:
        return [r for r in self.resources if r.kind == kind]

    def _slot_resources_from_all_current(self) -> Dict[SlotKey, Set[int]]:
        """Recursos ocupados considerando assignments definitivos + temporales."""
        act_map = {a.id: a for a in self.activities}
        slot_resources: Dict[SlotKey, Set[int]] = {}

        for asg in (self.assignments + self.pending_temp_assignments):
            act = act_map.get(asg.activity_id)
            if not act:
                continue
            day = asg.placement.day
            start = asg.placement.start_block_index
            for bi in range(start, start + act.duration_blocks):
                slot_resources.setdefault((day, bi), set()).update(act.required_resource_ids)

        return slot_resources

    def _can_place_manual_pending(self, act: Activity, day: int, start_block_index: int) -> bool:
        blocks = sorted(self.template.blocks, key=lambda b: b.index)
        if start_block_index < 0 or start_block_index + act.duration_blocks > len(blocks):
            return False

        slot_resources = self._slot_resources_from_all_current()
        required = act.required_resource_ids
        block_idxs = range(start_block_index, start_block_index + act.duration_blocks)

        # Conflictos por recursos
        for bi in block_idxs:
            used = slot_resources.get((day, bi), set())
            if used & required:
                return False

        # Disponibilidad (solo si está registrada)
        for rid in required:
            allowed = self.availability.get(rid)
            if allowed is None:
                continue
            for bi in block_idxs:
                if (day, bi) not in allowed:
                    return False

        return True

    # ======================================================
    # Preview grid
    # ======================================================
    def rebuild_preview_headers(self):
        days_sorted = sorted(self.template.days)
        blocks = sorted(self.template.blocks, key=lambda b: b.index)

        self.preview.setRowCount(len(blocks))
        self.preview.setColumnCount(len(days_sorted))

        self.preview.setHorizontalHeaderLabels([DAY_NAMES[d] for d in days_sorted])
        self.preview.setVerticalHeaderLabels(
            [f"{b.code}  {fmt(b.start_min)}-{fmt(b.end_min)}" for b in blocks]
        )

    def clear_preview(self):
        self.preview.clearContents()
        for r in range(self.preview.rowCount()):
            for c in range(self.preview.columnCount()):
                item = QTableWidgetItem("")
                item.setTextAlignment(Qt.AlignCenter)
                self.preview.setItem(r, c, item)

    def _highlight_pending_slots(self):
        if self.pending_activity_id is None:
            return

        act_map = {a.id: a for a in self.activities}
        act = act_map.get(self.pending_activity_id)
        if not act:
            self.cancel_pending_placements()
            return

        days_sorted = sorted(self.template.days)
        blocks = sorted(self.template.blocks, key=lambda b: b.index)

        for col, day in enumerate(days_sorted):
            for row in range(len(blocks)):
                if self._can_place_manual_pending(act, day, row):
                    item = self.preview.item(row, col)
                    if item is None:
                        item = QTableWidgetItem("")
                        item.setTextAlignment(Qt.AlignCenter)
                        self.preview.setItem(row, col, item)

                    # ✅ verde oscuro + letras visibles
                    item.setBackground(QColor(60, 140, 60))
                    item.setForeground(QColor(255, 255, 255))

                    # Si dura más de 1 bloque, marcamos inicio
                    if act.duration_blocks > 1 and item.text().strip() == "":
                        item.setText("✅")

    def render_preview(self):
        self.preview.clearSpans()
        self.clear_preview()

        days_sorted = sorted(self.template.days)
        day_to_col = {d: i for i, d in enumerate(days_sorted)}
        act_map = {a.id: a for a in self.activities}

        # Pintar asignaciones (definitivas + temporales)
        for asg in (self._filtered_assignments() + self.pending_temp_assignments):
            act = act_map.get(asg.activity_id)
            if not act:
                continue

            col = day_to_col.get(asg.placement.day)
            if col is None:
                continue
            row = asg.placement.start_block_index
            if row < 0 or row >= self.preview.rowCount():
                continue

            if act.duration_blocks > 1:
                self.preview.setSpan(row, col, act.duration_blocks, 1)

            item = QTableWidgetItem(cell_text(act))
            item.setTextAlignment(Qt.AlignCenter)
            item.setForeground(QColor(220, 220, 220))
            self.preview.setItem(row, col, item)

        self._highlight_pending_slots()

    # ======================================================
    # Configuración de tiempos
    # ======================================================
    def aplicar_tiempos(self):
        try:
            start = parse_hhmm(self.in_entrada.text())
            end = parse_hhmm(self.in_salida.text())
            ses = int(self.sp_sesion_min.value())
            ra = int(self.sp_receso_despues.value())
            rm = int(self.sp_receso_min.value())
            blocks = build_blocks_educativo(start, end, ses, ra, rm)
        except Exception as e:
            QMessageBox.warning(self, "Error", str(e))
            return

        self.template = ProjectTemplate(name="Horario actualizado", days=self.template.days, blocks=blocks)
        self.rebuild_preview_headers()
        self.assignments = []
        self.cancel_pending_placements()
        self.preview.clearSpans()
        self.clear_preview()

    # ======================================================
    # Dropdowns
    # ======================================================
    def refresh_dropdowns(self):
        self.cb_salon.clear()
        for r in self._resources_by_kind("salon"):
            self.cb_salon.addItem(r.name, r.id)

        self.cb_aula.clear()
        for r in self._resources_by_kind("aula"):
            self.cb_aula.addItem(r.name, r.id)

        self.cb_docente.clear()
        for r in self._resources_by_kind("docente"):
            self.cb_docente.addItem(r.name, r.id)

    def refresh_view_selector(self):
        tipo = self.cb_view_type.currentText()
        self.cb_view_target.blockSignals(True)
        self.cb_view_target.clear()

        if tipo == "Todo":
            self.cb_view_target.addItem("(Todo)", None)
        elif tipo == "Docente":
            for r in self._resources_by_kind("docente"):
                self.cb_view_target.addItem(r.name, r.id)
        elif tipo == "Aula":
            for r in self._resources_by_kind("aula"):
                self.cb_view_target.addItem(r.name, r.id)
        elif tipo == "Clase":
            for r in self._resources_by_kind("salon"):
                self.cb_view_target.addItem(r.name, r.id)

        self.cb_view_target.blockSignals(False)
        self.render_preview()

    def _current_filter_resource_id(self) -> Optional[int]:
        tipo = self.cb_view_type.currentText()
        rid = self.cb_view_target.currentData()
        if tipo == "Todo" or rid is None:
            return None
        return rid

    def _filtered_assignments(self) -> List[Assignment]:
        rid = self._current_filter_resource_id()
        all_assignments = self.assignments + self.pending_temp_assignments  # 🔑 incluir temporales

        if rid is None:
            return all_assignments

        act_map = {a.id: a for a in self.activities}
        out: List[Assignment] = []
        for asg in all_assignments:
            act = act_map.get(asg.activity_id)
            if act and rid in act.required_resource_ids:
                out.append(asg)
        return out

    def _filtered_activities(self) -> List[Activity]:
        rid = self._current_filter_resource_id()
        if rid is None:
            return self.activities
        return [a for a in self.activities if rid in a.required_resource_ids]

# ======================================================
# Recursos
# ======================================================
    def add_resource(self, kind: str):
        # Elegir la tabla y el QLineEdit según el tipo
        if kind == "docente":
            name_input = self.in_res_name_doc
            tbl = self.tbl_docentes
        elif kind == "aula":
            name_input = self.in_res_name_aula
            tbl = self.tbl_aulas
        elif kind == "salon":
            name_input = self.in_res_name_salon
            tbl = self.tbl_salones
        else:
            return

        name = name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Falta", "Pon el nombre del recurso.")
            return

        # Crear recurso
        r = Resource(self._rid, name, kind)
        self._rid += 1
        self.resources.append(r)

    # Agregar a la tabla correspondiente
        row = tbl.rowCount()
        tbl.insertRow(row)
        tbl.setItem(row, 0, QTableWidgetItem(str(r.id)))
        tbl.setItem(row, 1, QTableWidgetItem(r.name))

    # Limpiar QLineEdit
        name_input.setText("")

        self.refresh_dropdowns()
        self.refresh_view_selector()

 
    def delete_resource(self, kind: str):
        # Elegir tabla según tipo
        if kind == "docente":
            tbl = self.tbl_docentes
        elif kind == "aula":
            tbl = self.tbl_aulas
        elif kind == "salon":
            tbl = self.tbl_salones
        else:
            return

        row = tbl.currentRow()
        if row < 0:
            return

        rid = int(tbl.item(row, 0).text())

    # Revisar conflictos con actividades
        for act in self.activities:
            if rid in act.required_resource_ids:
                QMessageBox.warning(self, "Error", "No puedes borrar un recurso usado por una actividad.")
                return

    # Borrar recurso
        self.resources = [r for r in self.resources if r.id != rid]
        tbl.removeRow(row)

        if rid in self.availability:
            del self.availability[rid]

        self.refresh_dropdowns()
        self.refresh_view_selector()


    def editar_disponibilidad_docente(self):
        row = self.tbl_docentes.currentRow()
        if row < 0:
            return

        rid = int(self.tbl_docentes.item(row, 0).text())
        name = self.tbl_docentes.item(row, 1).text()

        cur = self.availability.get(rid, set())
        dlg = DisponibilidadDialog(self, self.template, cur, name)

        if dlg.exec() == QDialog.Accepted:
            self.availability[rid] = dlg.selected_slots()
            QMessageBox.information(self, "Listo", "Disponibilidad guardada.")
    # ======================================================
    # Actividades
    # ======================================================
    def add_activity(self):
        title = self.in_title.text().strip()
        if not title:
            QMessageBox.warning(self, "Error", "Pon un nombre de curso.")
            return

        if self.cb_salon.count() == 0 or self.cb_aula.count() == 0 or self.cb_docente.count() == 0:
            QMessageBox.warning(self, "Error", "Debes registrar salón, aula y docente.")
            return

        salon_id = int(self.cb_salon.currentData())
        aula_id = int(self.cb_aula.currentData())
        docente_id = int(self.cb_docente.currentData())

        dur = int(self.in_duration.value())
        ses = int(self.in_sessions.value())

        req = frozenset([salon_id, aula_id, docente_id])

        act = Activity(
            id=self._aid,
            title=title,
            room_text=self.cb_aula.currentText(),
            teacher_text=self.cb_docente.currentText(),
            duration_blocks=dur,
            sessions_per_week=ses,
            required_resource_ids=req,
        )
        self._aid += 1
        self.activities.append(act)

        row = self.tbl_activities.rowCount()
        self.tbl_activities.insertRow(row)
        self.tbl_activities.setItem(row, 0, QTableWidgetItem(str(act.id)))
        self.tbl_activities.setItem(row, 1, QTableWidgetItem(title))
        self.tbl_activities.setItem(row, 2, QTableWidgetItem(self.cb_salon.currentText()))
        self.tbl_activities.setItem(row, 3, QTableWidgetItem(self.cb_aula.currentText()))
        self.tbl_activities.setItem(row, 4, QTableWidgetItem(self.cb_docente.currentText()))
        self.tbl_activities.setItem(row, 5, QTableWidgetItem(str(dur)))
        self.tbl_activities.setItem(row, 6, QTableWidgetItem(str(ses)))

        # ---- entrar en modo selección manual ----
        self.pending_activity_id = act.id
        self.pending_total_sessions = act.sessions_per_week
        self.pending_next_session_no = 1
        self.pending_temp_assignments = []

        self.btn_place_save.setVisible(True)
        self.btn_place_cancel.setVisible(True)
        self.btn_place_save.setEnabled(False)

        self.render_preview()

        QMessageBox.information(
            self,
            "Colocar actividad",
            f"Selecciona {self.pending_total_sessions} bloque(s) verdes.\n"
            "Luego presiona 'Guardar colocación'."
        )

    def delete_activity(self):
        row = self.tbl_activities.currentRow()
        if row < 0:
            return

        aid = int(self.tbl_activities.item(row, 0).text())
        self.activities = [a for a in self.activities if a.id != aid]
        self.tbl_activities.removeRow(row)

        self.assignments = [a for a in self.assignments if a.activity_id != aid]
        if self.pending_activity_id == aid:
            self.cancel_pending_placements()

        self.preview.clearSpans()
        self.render_preview()


    # ======================================================
    # Guardar/Cancelar
    # ======================================================
    def save_pending_placements(self):
        if self.pending_activity_id is None:
            return

        if len(self.pending_temp_assignments) != self.pending_total_sessions:
            QMessageBox.warning(self, "Falta", "Aún no seleccionaste todas las sesiones.")
            return

        self.assignments.extend(self.pending_temp_assignments)

        self.pending_activity_id = None
        self.pending_total_sessions = 0
        self.pending_next_session_no = 1
        self.pending_temp_assignments = []

        self.btn_place_save.setVisible(False)
        self.btn_place_cancel.setVisible(False)
        self.btn_place_save.setEnabled(False)

        self.render_preview()
        QMessageBox.information(self, "Guardado", "Sesiones guardadas correctamente.")

    def cancel_pending_placements(self):
        self.pending_activity_id = None
        self.pending_total_sessions = 0
        self.pending_next_session_no = 1
        self.pending_temp_assignments = []

        self.btn_place_save.setVisible(False)
        self.btn_place_cancel.setVisible(False)
        self.btn_place_save.setEnabled(False)

        self.render_preview()

    # ======================================================
    # Scheduling auto total (botón)
    # ======================================================
    def actualizar_horario(self):
        if not self.activities:
            QMessageBox.warning(self, "Error", "No hay actividades.")
            return

        self.cancel_pending_placements()
        result: ScheduleResult = generate_schedule(self.template, self.activities, self.availability)

        self.assignments = result.assignments
        self.render_preview()

        msg = f"Asignadas: {len(result.assignments)}"
        if result.unscheduled:
            msg += f"\nNo programadas: {len(result.unscheduled)}"
        QMessageBox.information(self, "Horario actualizado", msg)

    # ======================================================
    # Export
    # ======================================================
    def exportar(self):

        if not self.activities:
            QMessageBox.warning(self, "Error", "Primero agrega actividades.")
            return

    # 👈 VALIDACIÓN: Solo permitir exportar si hay algo seleccionado
        rid = self.cb_view_target.currentData()
        if rid is None:
            QMessageBox.warning(self, "Error", "Por favor, selecciona un docente, aula o clase específica.")
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar Excel",
            "horario.xlsx",
            "Excel (*.xlsx)"
        )

        if not path:
            return

        tipo = self.cb_view_type.currentText()
        rid = self.cb_view_target.currentData()
        nombre = self.cb_view_target.currentText()

        all_asgs = self.assignments + self.pending_temp_assignments

    # -------------------------------
    # Determinar datos a exportar
    # -------------------------------
        if tipo == "Todo" or rid is None:

            acts = self.activities
            sgs = all_asgs
            titulo = "Horario completo"
            filter_kind = None
            filter_id = None

        else:
        # 🔥 MAPEO CORRECTO - Esta es la única parte que cambia
            kind_map = {
                "Docente": "docente",
                "Aula": "aula",
                "Clase": "salon"  # 👈 Clave: "Clase" → "salon"
            }
            filter_kind = kind_map.get(tipo, tipo.lower())
    
            acts = [
                a for a in self.activities
                if rid in a.required_resource_ids
            ]

            act_ids = {a.id for a in acts}

            asgs = [
                asg for asg in all_asgs
                if asg.activity_id in act_ids
            ]

            titulo = nombre
            filter_id = rid

    # -------------------------------
    # PROGRESO
    # -------------------------------
        self.dialog = ProgressDialog()
        self.dialog.show()

    # -------------------------------
    # WORKER
    # -------------------------------
        self.worker = ExportWorker(
            path=path,
            template=self.template,
            activities=acts,
            assignments=asgs,
            resources=self.resources,
            filter_kind=filter_kind,
            filter_id=filter_id,
            titulo=titulo
        )

        self.worker.progreso.connect(self.dialog.set_progress)
        self.worker.terminado.connect(self.exportacion_terminada)
        self.worker.start()




    def exportacion_terminada(self):

        self.dialog.set_progress(100)

        QMessageBox.information(
            self,
            "Exportado",
            "Archivo generado correctamente"
        )

        self.dialog.close()

    def refresh_view_selector(self):
        tipo = self.cb_view_type.currentText()
        self.cb_view_target.blockSignals(True)
        self.cb_view_target.clear()

        if tipo == "Todo":
            #self.cb_view_target.addItem("(Todo)", None)
            pass
        elif tipo == "Docente":
            for r in self._resources_by_kind("docente"):
                self.cb_view_target.addItem(r.name, r.id)
        elif tipo == "Aula":
            for r in self._resources_by_kind("aula"):
                self.cb_view_target.addItem(r.name, r.id)
        elif tipo == "Clase":
            for r in self._resources_by_kind("salon"):
                self.cb_view_target.addItem(r.name, r.id)

        self.cb_view_target.blockSignals(False)
        self.render_preview()

    # ======================================================
    # Demo inicial
    # ======================================================
    def seed_demo(self):
        if self.resources:
            return

        demo_res = [
          
        ]

        for name, kind in demo_res:
            r = Resource(self._rid, name, kind)
            self._rid += 1
            self.resources.append(r)

            if kind == "docente":
                tbl=self.tbl_docentes
            elif kind == "aula":
                tbl=self.tbl_aulas
            elif kind == "salon":
                tbl=self.tbl_salones 
            else:
                continue

            row = tbl.rowCount()
            tbl.insertRow(row)
            tbl.setItem(row, 0, QTableWidgetItem(str(r.id)))
            tbl.setItem(row, 1, QTableWidgetItem(r.name))
            

        self.refresh_dropdowns()
        self.refresh_view_selector()
        self.render_preview()
    # ======================================================
    # =================== HORARIO DOCENTE =================
    # ======================================================
    def generar_horario_docente_predefinido(self):
        """
        Genera un horario tentativo para un docente según su disponibilidad
        y las actividades que tiene asignadas, usando la lógica de bloques libres.
        """
        # 1️⃣ Seleccionamos docente de dropdown
        row = self.tbl_resources.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Selecciona un docente para generar su horario.")
            return

        rid = int(self.tbl_resources.item(row, 0).text())
        kind = self.tbl_resources.item(row, 2).text()
        if kind != "docente":
            QMessageBox.warning(self, "Error", "Solo se puede generar horario de docentes.")
            return

        # 2️⃣ Filtramos actividades de este docente
        actividades_docente = [a for a in self.activities if rid in a.required_resource_ids]
        if not actividades_docente:
            QMessageBox.warning(self, "Error", "Este docente no tiene actividades asignadas.")
            return

        # 3️⃣ Cancelamos colocaciones manuales actuales
        self.cancel_pending_placements()

        # 4️⃣ Generamos asignaciones temporales según disponibilidad
        temp_assignments: List[Assignment] = []
        days_sorted = sorted(self.template.days)
        blocks_sorted = sorted(self.template.blocks, key=lambda b: b.index)

        slot_resources = self._slot_resources_from_all_current()

        for act in actividades_docente:
            sesiones_colocadas = 0
            for day in days_sorted:
                for row_idx, block in enumerate(blocks_sorted):
                    if sesiones_colocadas >= act.sessions_per_week:
                        break
                    # Reviso si se puede colocar según disponibilidad y recursos
                    can_place = True
                    for bi in range(row_idx, row_idx + act.duration_blocks):
                        if bi >= len(blocks_sorted):
                            can_place = False
                            break
                        used = slot_resources.get((day, bi), set())
                        if used & act.required_resource_ids:
                            can_place = False
                            break
                        allowed = self.availability.get(rid)
                        if allowed and (day, bi) not in allowed:
                            can_place = False
                            break
                    if can_place:
                        temp_assignments.append(
                            Assignment(
                                activity_id=act.id,
                                session_no=sesiones_colocadas + 1,
                                placement=Placement(day=day, start_block_index=row_idx)
                            )
                        )
                        sesiones_colocadas += 1
                        # Marcar slots como ocupados
                        for bi in range(row_idx, row_idx + act.duration_blocks):
                            slot_resources.setdefault((day, bi), set()).update(act.required_resource_ids)
                if sesiones_colocadas >= act.sessions_per_week:
                    break

            if sesiones_colocadas < act.sessions_per_week:
                QMessageBox.warning(
                    self,
                    "Aviso",
                    f"No se pudieron colocar todas las sesiones de {act.title} según disponibilidad."
                )

        # 5️⃣ Guardamos temporal y activamos botones para aceptar/cancelar
        self.pending_temp_assignments = temp_assignments
        self.pending_activity_id = None
        self.pending_total_sessions = 0
        self.pending_next_session_no = 1

        self.btn_place_save.setVisible(True)
        self.btn_place_cancel.setVisible(True)
        self.btn_place_save.setEnabled(True)

        self.render_preview()

        QMessageBox.information(self, "Horario generado",
                                "Horario predefinido generado según disponibilidad.\n"
                                "Si te gusta, presiona 'Guardar colocación', "
                                "si no, ajusta manualmente.")
        
    def on_preview_click(self, row: int, col: int):
        # Si estamos colocando manualmente, usamos el modo actual
        if self.pending_activity_id is not None:
         # ... código actual para seleccionar bloques verdes
            return
        

    def on_preview_click(self, row: int, col: int):
        days_sorted = sorted(self.template.days)

    # -------------------------
    # Modo colocación manual
    # -------------------------
        if self.pending_activity_id is not None:
            if col < 0 or col >= len(days_sorted):
                return
            day = days_sorted[col]

            act_map = {a.id: a for a in self.activities}
            act = act_map.get(self.pending_activity_id)
            if not act:
                self.cancel_pending_placements()
                return

            if self.pending_next_session_no > self.pending_total_sessions:
                return

            if not self._can_place_manual_pending(act, day, row):
                QMessageBox.warning(self, "No válido", "No se puede colocar ahí (conflicto o disponibilidad).")
                return

            self.pending_temp_assignments.append(
                Assignment(
                    activity_id=act.id,
                    session_no=self.pending_next_session_no,
                    placement=Placement(day=day, start_block_index=row),
                )
            )
            self.pending_next_session_no += 1

            if self.pending_next_session_no > self.pending_total_sessions:
                self.btn_place_save.setEnabled(True)

            self.render_preview()
            return  # Salimos porque ya manejamos el click en modo manual

    # -------------------------
    # Modo eliminación rápida
    # -------------------------
        item = self.preview.item(row, col)
        if not item or not item.text():
            return

    # Buscar la actividad asignada en esa celda
        act_id = None
        for asg in self.assignments:
            if asg.placement.day == days_sorted[col] and asg.placement.start_block_index == row:
                act_id = asg.activity_id
                break

        if act_id is None:
            return

        act_map = {a.id: a for a in self.activities}
        act = act_map.get(act_id)
        if not act:
            return

    # Confirmación antes de eliminar
        if QMessageBox.question(self, "Eliminar actividad", f"¿Eliminar {act.title}?") != QMessageBox.Yes:
            return

    # Borrar actividad y asignaciones
        self.activities = [a for a in self.activities if a.id != act_id]
        self.assignments = [a for a in self.assignments if a.activity_id != act_id]

    # Actualizar tabla de actividades
        for r in range(self.tbl_activities.rowCount()):
            if int(self.tbl_activities.item(r, 0).text()) == act_id:
                self.tbl_activities.removeRow(r)
                break

    # Renderizar de nuevo la vista
        self.render_preview()






def main():
    app = QApplication(sys.argv)
    
    # 🎨 TEMA OSCURO GLOBAL
    app.setStyleSheet("""
        /* Fondo general */
        QWidget {
            background-color: #1e1e1e;
            color: #ffffff;
        }
        
        /* Botones */
        QPushButton {
            background-color: #2d2d2d;
            color: #ffffff;
            border: 1px solid #3d3d3d;
            padding: 5px;
            border-radius: 3px;
        }
        QPushButton:hover {
            background-color: #3d3d3d;
        }
        QPushButton:pressed {
            background-color: #1d1d1d;
        }
        
        /* Labels */
        QLabel {
            color: #ffffff;
        }
        
        /* LineEdits */
        QLineEdit {
            background-color: #2d2d2d;
            color: #ffffff;
            border: 1px solid #3d3d3d;
            padding: 3px;
        }
        
        /* SpinBoxes */
        QSpinBox {
            background-color: #2d2d2d;
            color: #ffffff;
            border: 1px solid #3d3d3d;
        }
        
        /* ComboBoxes */
        QComboBox {
            background-color: #2d2d2d;
            color: #ffffff;
            border: 1px solid #3d3d3d;
            padding: 3px;
        }
        QComboBox::drop-down {
            border: none;
        }
        QComboBox QAbstractItemView {
            background-color: #2d2d2d;
            color: #ffffff;
            selection-background-color: #3d3d3d;
        }
        
        /* Tablas */
        QTableWidget {
            background-color: #2d2d2d;
            color: #ffffff;
            alternate-background-color: #252525;
            gridline-color: #3d3d3d;
        }
        QTableWidget::item {
            padding: 5px;
        }
        QTableWidget::item:selected {
            background-color: #3d3d3d;
        }
        QHeaderView::section {
            background-color: #1e1e1e;
            color: #ffffff;
            padding: 5px;
            border: 1px solid #3d3d3d;
        }
        
        /* GroupBox */
        QGroupBox {
            color: #ffffff;
            border: 1px solid #3d3d3d;
            margin-top: 10px;
            padding-top: 10px;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 5px;
        }
        
        /* TabWidget */
        QTabWidget::pane {
            border: 1px solid #3d3d3d;
            background-color: #1e1e1e;
        }
        QTabBar::tab {
            background-color: #2d2d2d;
            color: #ffffff;
            padding: 5px 10px;
            margin-right: 2px;
        }
        QTabBar::tab:selected {
            background-color: #3d3d3d;
        }
        QTabBar::tab:hover {
            background-color: #353535;
        }
        
        /* Scrollbars */
        QScrollBar:vertical {
            background-color: #1e1e1e;
            width: 12px;
        }
        QScrollBar::handle:vertical {
            background-color: #3d3d3d;
            min-height: 20px;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            height: 0px;
        }
        
        /* Dialogs */
        QDialog {
            background-color: #1e1e1e;
            color: #ffffff;
        }
        
        /* Message boxes */
        QMessageBox {
            background-color: #1e1e1e;
            color: #ffffff;
        }
        
        /* ProgressBar */
        QProgressBar {
            background-color: #2d2d2d;
            color: #ffffff;
            border: 1px solid #3d3d3d;
            text-align: center;
        }
        QProgressBar::chunk {
            background-color: #4caf50;
        }
    """)
    
    w = MainWindow()
    w.showMaximized()
    
    settings = QSettings("MiEmpresa", "GeneradorHorarios")
    primera_vez = settings.value("primera_vez", True, type=bool)
    
    if primera_vez:
        dialog = WelcomeDialog(w)
        dialog.exec()
        
        if dialog.no_mostrar_nuevamente():
            settings.setValue("primera_vez", False)
    
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
