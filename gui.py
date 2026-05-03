from pathlib import Path
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QComboBox, QPushButton, QCheckBox, QLineEdit,
    QFileDialog, QProgressBar, QTextEdit, QGroupBox, QGridLayout,
    QMessageBox, QTabWidget, QScrollArea, QSizePolicy, QInputDialog
)
from PyQt6.QtCore import pyqtSignal, Qt


class ProgressBarWithCenteredText(QWidget):
    """QProgressBar cuyo texto de porcentaje se centra siempre en el chunk realizado."""

    def __init__(self, bar_object_name: str = "", parent=None):
        super().__init__(parent)
        self._bar = QProgressBar(self)
        self._bar.setTextVisible(False)
        if bar_object_name:
            self._bar.setObjectName(bar_object_name)

        self._label = QLabel(self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setStyleSheet(
            "background-color: rgba(0,0,0,140);"
            "color: white;"
            "border-radius: 3px;"
            "padding: 1px 6px;"
            "font-weight: bold;"
            "font-size: 9pt;"
        )
        self._label.setText("0%")
        self._label.adjustSize()
        self.setMinimumHeight(22)

    def setValue(self, value: int):
        self._bar.setValue(value)
        self._label.setText(f"{value}%")
        self._label.adjustSize()
        self._update_label_pos()

    def value(self) -> int:
        return self._bar.value()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._bar.setGeometry(self.rect())
        self._update_label_pos()

    def _update_label_pos(self):
        value = self._bar.value()
        bar_width = self._bar.width()
        chunk_width = bar_width * value / 100.0
        label_w = self._label.width()
        label_h = self._label.height()
        x = int(chunk_width / 2 - label_w / 2)
        x = max(2, min(x, bar_width - label_w - 2))
        y = int((self.height() - label_h) / 2)
        self._label.move(x, y)


class MainWindow(QMainWindow):
    # Signals -> Controller
    request_backup = pyqtSignal(dict)
    request_multi_backup = pyqtSignal(dict)
    request_restore = pyqtSignal(dict)
    cancel_backup_requested = pyqtSignal()
    cancel_multi_backup_requested = pyqtSignal()
    cancel_restore_requested = pyqtSignal()

    def __init__(self, controller):
        super().__init__()
        self._controller = controller
        self.setWindowTitle("Migrador de Perfiles Windows")
        self.setMinimumSize(800, 700)

        # Wire controller -> view
        self._controller.backup_progress.connect(self._on_backup_progress)
        self._controller.backup_log.connect(self._on_backup_log)
        self._controller.backup_finished.connect(self._on_backup_finished)
        self._controller.restore_progress.connect(self._on_restore_progress)
        self._controller.restore_log.connect(self._on_restore_log)
        self._controller.restore_finished.connect(self._on_restore_finished)
        self._controller.show_error.connect(self._on_show_error)
        self._controller.show_info.connect(self._on_show_info)
        self._controller.busy_changed.connect(self._on_busy_changed)

        # Wire view -> controller
        self.request_backup.connect(self._controller.start_backup)
        self.request_multi_backup.connect(self._controller.start_multiple_backup)
        self.request_restore.connect(self._controller.start_restore)
        self.cancel_backup_requested.connect(self._controller.cancel_backup)
        self.cancel_multi_backup_requested.connect(self._controller.cancel_multiple_backup)
        self.cancel_restore_requested.connect(self._controller.cancel_restore)

        tabs = QTabWidget()
        self.setCentralWidget(tabs)

        self.backup_tab = self._build_backup_tab()
        tabs.addTab(self.backup_tab, "&Backup")

        self.multi_backup_tab = self._build_multi_backup_tab()
        tabs.addTab(self.multi_backup_tab, "Backup &Múltiple")

        self.restore_tab = self._build_restore_tab()
        tabs.addTab(self.restore_tab, "&Restore")

        self.statusBar().showMessage("Listo")

        self._load_profiles()

    # ------------------------------------------------------------------
    # Backup tab
    # ------------------------------------------------------------------
    def _build_backup_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Contenedor de todo el formulario (se deshabilita durante operación)
        self.backup_content = QWidget()
        form_layout = QVBoxLayout(self.backup_content)
        form_layout.setContentsMargins(0, 0, 0, 0)

        # --- Fuente del perfil ---
        row_profile = QHBoxLayout()
        row_profile.addWidget(QLabel("Perfil de origen:"))
        self.cmb_profile = QComboBox()
        self.cmb_profile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cmb_profile.currentIndexChanged.connect(self._on_profile_changed)
        row_profile.addWidget(self.cmb_profile)
        form_layout.addLayout(row_profile)

        # --- Modo offline ---
        self.chk_offline = QCheckBox("Sistema &offline (disco externo / Windows que no arranca)")
        self.chk_offline.setToolTip(
            "Actívalo si el perfil proviene de un disco conectado externamente o un sistema que no inicia. "
            "En este modo no se puede exportar el registro HKCU activo."
        )
        self.chk_offline.toggled.connect(self._on_offline_toggled)
        form_layout.addWidget(self.chk_offline)

        row_offline = QHBoxLayout()
        row_offline.addWidget(QLabel("Carpeta del perfil:"))
        self.txt_offline_path = QLineEdit()
        self.txt_offline_path.setEnabled(False)
        self.txt_offline_path.setPlaceholderText("Selecciona la carpeta del perfil offline...")
        row_offline.addWidget(self.txt_offline_path)
        self.btn_browse_offline = QPushButton("E&xaminar...")
        self.btn_browse_offline.setEnabled(False)
        self.btn_browse_offline.setToolTip("Seleccionar carpeta del perfil manualmente")
        self.btn_browse_offline.clicked.connect(self._browse_offline_path)
        row_offline.addWidget(self.btn_browse_offline)
        form_layout.addLayout(row_offline)

        row_user = QHBoxLayout()
        lbl_user = QLabel("&Usuario:")
        self.txt_username = QLineEdit()
        self.txt_username.setEnabled(False)
        self.txt_username.setPlaceholderText("Nombre de usuario del perfil")
        lbl_user.setBuddy(self.txt_username)
        row_user.addWidget(lbl_user)
        row_user.addWidget(self.txt_username)
        lbl_domain = QLabel("&Dominio:")
        self.txt_domain = QLineEdit()
        self.txt_domain.setEnabled(False)
        self.txt_domain.setPlaceholderText("Opcional (ej: EMPRESA)")
        lbl_domain.setBuddy(self.txt_domain)
        row_user.addWidget(lbl_domain)
        row_user.addWidget(self.txt_domain)
        form_layout.addLayout(row_user)

        # --- NTUSER.DAT manual ---
        row_ntuser = QHBoxLayout()
        self.chk_ntuser = QCheckBox("Incluir &NTUSER.DAT (hive de registro del perfil offline)")
        self.chk_ntuser.setEnabled(False)
        self.chk_ntuser.setToolTip(
            "Incluye el archivo NTUSER.DAT dentro del backup bajo Registry/NTUSER.DAT. "
            "Puedes cargarlo manualmente posteriormente con reg load."
        )
        row_ntuser.addWidget(self.chk_ntuser)
        self.txt_ntuser_path = QLineEdit()
        self.txt_ntuser_path.setEnabled(False)
        self.txt_ntuser_path.setPlaceholderText("Ruta a NTUSER.DAT")
        row_ntuser.addWidget(self.txt_ntuser_path)
        self.btn_browse_ntuser = QPushButton("E&xaminar...")
        self.btn_browse_ntuser.setEnabled(False)
        self.btn_browse_ntuser.clicked.connect(self._browse_ntuser)
        row_ntuser.addWidget(self.btn_browse_ntuser)
        form_layout.addLayout(row_ntuser)

        # --- Carpetas ---
        grp_folders = QGroupBox("Carpetas a incluir")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scroll_widget = QWidget()
        grid = QGridLayout(scroll_widget)
        grid.setVerticalSpacing(10)
        grid.setHorizontalSpacing(16)
        self.folder_checks = []
        self.grid_folders = grid
        scroll.setWidget(scroll_widget)
        grp_layout = QVBoxLayout(grp_folders)
        grp_layout.addWidget(scroll)

        # --- Opciones ---
        grp_opts = QGroupBox("Opciones de compresión")
        opts_layout = QGridLayout(grp_opts)

        lbl_fmt = QLabel("&Formato:")
        self.cmb_format = QComboBox()
        self.cmb_format.addItems(["zip", "tar.gz"])
        lbl_fmt.setBuddy(self.cmb_format)
        opts_layout.addWidget(lbl_fmt, 0, 0)
        opts_layout.addWidget(self.cmb_format, 0, 1)

        lbl_level = QLabel("Nivel &ZIP (0-9):")
        self.spn_level = QComboBox()
        self.spn_level.addItems([str(i) for i in range(10)])
        self.spn_level.setCurrentIndex(6)
        lbl_level.setBuddy(self.spn_level)
        opts_layout.addWidget(lbl_level, 1, 0)
        opts_layout.addWidget(self.spn_level, 1, 1)

        self.chk_registry = QCheckBox("Incluir exportación de registro &HKCU")
        self.chk_registry.setChecked(True)
        self.chk_registry.setToolTip("Exporta la rama HKCU del registro actual y la guarda dentro del backup.")
        opts_layout.addWidget(self.chk_registry, 2, 0, 1, 2)

        # Contraseña (solo ZIP)
        self.chk_password = QCheckBox("Proteger con &contraseña")
        self.chk_password.setToolTip("Solo disponible para formato ZIP. Utiliza cifrado AES-256.")
        self.chk_password.setEnabled(True)
        self.chk_password.toggled.connect(self._on_password_toggled)
        opts_layout.addWidget(self.chk_password, 3, 0, 1, 2)

        self.txt_password = QLineEdit()
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_password.setPlaceholderText("Contraseña del ZIP")
        self.txt_password.setEnabled(False)
        opts_layout.addWidget(self.txt_password, 4, 0, 1, 2)
        self.cmb_format.currentTextChanged.connect(self._on_format_changed)

        # --- Exclusiones ---
        grp_excl = QGroupBox("Exclusiones (editables, una por línea)")
        excl_layout = QVBoxLayout(grp_excl)
        self.txt_exclusions = QTextEdit()
        self.txt_exclusions.setPlainText("\n".join(self._controller.default_exclusions()))
        self.txt_exclusions.setToolTip(
            "Patrones de exclusión aplicados durante el backup. "
            "Soporta comodines tipo *.tmp y rutas parciales."
        )
        excl_layout.addWidget(self.txt_exclusions)

        # --- 3 columnas: Carpetas | Opciones | Exclusiones ---
        row_middle = QHBoxLayout()
        row_middle.addWidget(grp_folders, stretch=2)
        row_middle.addWidget(grp_opts, stretch=1)
        row_middle.addWidget(grp_excl, stretch=2)
        form_layout.addLayout(row_middle)

        # --- Destino ---
        row_dest = QHBoxLayout()
        lbl_output = QLabel("Archivo de &salida:")
        self.txt_output = QLineEdit()
        self.txt_output.setPlaceholderText("Ruta donde se guardará el archivo comprimido")
        lbl_output.setBuddy(self.txt_output)
        row_dest.addWidget(lbl_output)
        row_dest.addWidget(self.txt_output)
        btn_browse = QPushButton("E&xaminar...")
        btn_browse.setToolTip("Seleccionar ubicación y nombre del backup")
        btn_browse.clicked.connect(self._browse_output)
        row_dest.addWidget(btn_browse)
        form_layout.addLayout(row_dest)

        layout.addWidget(self.backup_content)

        # --- Progreso ---
        self.prog_backup = ProgressBarWithCenteredText("progressBackup")
        layout.addWidget(self.prog_backup)

        # --- Log ---
        self.log_backup = QTextEdit()
        self.log_backup.setObjectName("logBackup")
        self.log_backup.setReadOnly(True)
        self.log_backup.setPlaceholderText("Log de operación...")
        self.log_backup.setMinimumHeight(120)
        layout.addWidget(self.log_backup)

        # --- Botones log ---
        row_log_btns = QHBoxLayout()
        btn_clear_backup = QPushButton("Limpiar &log")
        btn_clear_backup.clicked.connect(self.log_backup.clear)
        row_log_btns.addWidget(btn_clear_backup)
        btn_save_backup = QPushButton("&Guardar log...")
        btn_save_backup.clicked.connect(lambda: self._save_log(self.log_backup))
        row_log_btns.addWidget(btn_save_backup)
        row_log_btns.addStretch()
        layout.addLayout(row_log_btns)

        # --- Botones acción ---
        row_buttons = QHBoxLayout()
        self.btn_start_backup = QPushButton("&Iniciar Backup")
        self.btn_start_backup.setToolTip("Comenzar el proceso de backup")
        self.btn_start_backup.clicked.connect(self._start_backup)
        row_buttons.addWidget(self.btn_start_backup)
        self.btn_cancel_backup = QPushButton("&Cancelar")
        self.btn_cancel_backup.setEnabled(False)
        self.btn_cancel_backup.setToolTip("Cancelar la operación en curso")
        self.btn_cancel_backup.clicked.connect(self.cancel_backup_requested)
        row_buttons.addWidget(self.btn_cancel_backup)
        row_buttons.addStretch()
        layout.addLayout(row_buttons)

        return widget

    # ------------------------------------------------------------------
    # Multi-Backup tab
    # ------------------------------------------------------------------
    def _build_multi_backup_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        self.multi_content = QWidget()
        form_layout = QVBoxLayout(self.multi_content)
        form_layout.setContentsMargins(0, 0, 0, 0)

        # --- Lista de perfiles ---
        grp_profiles = QGroupBox("Perfiles disponibles")
        scroll_profiles = QScrollArea()
        scroll_profiles.setWidgetResizable(True)
        scroll_profiles.setMinimumHeight(140)
        scroll_widget = QWidget()
        self.multi_profile_layout = QVBoxLayout(scroll_widget)
        self.multi_profile_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.multi_profile_checks = []
        scroll_profiles.setWidget(scroll_widget)
        grp_layout = QVBoxLayout(grp_profiles)
        grp_layout.addWidget(scroll_profiles)

        # --- Carpetas comunes ---
        grp_folders = QGroupBox("Carpetas comunes a incluir")
        scroll_folders = QScrollArea()
        scroll_folders.setWidgetResizable(True)
        scroll_folders.setMinimumHeight(120)
        scroll_widget_f = QWidget()
        grid_folders = QGridLayout(scroll_widget_f)
        grid_folders.setVerticalSpacing(8)
        grid_folders.setHorizontalSpacing(12)
        self.multi_folder_checks = []
        self._populate_multi_folder_checks(grid_folders)
        scroll_folders.setWidget(scroll_widget_f)
        grp_layout_f = QVBoxLayout(grp_folders)
        grp_layout_f.addWidget(scroll_folders)

        # --- Opciones ---
        grp_opts = QGroupBox("Opciones de compresión")
        opts_layout = QGridLayout(grp_opts)

        lbl_fmt = QLabel("&Formato:")
        self.cmb_multi_format = QComboBox()
        self.cmb_multi_format.addItems(["zip", "tar.gz"])
        lbl_fmt.setBuddy(self.cmb_multi_format)
        opts_layout.addWidget(lbl_fmt, 0, 0)
        opts_layout.addWidget(self.cmb_multi_format, 0, 1)

        lbl_level = QLabel("Nivel &ZIP (0-9):")
        self.spn_multi_level = QComboBox()
        self.spn_multi_level.addItems([str(i) for i in range(10)])
        self.spn_multi_level.setCurrentIndex(6)
        lbl_level.setBuddy(self.spn_multi_level)
        opts_layout.addWidget(lbl_level, 1, 0)
        opts_layout.addWidget(self.spn_multi_level, 1, 1)

        self.chk_multi_password = QCheckBox("Proteger con &contraseña")
        self.chk_multi_password.setToolTip("Solo disponible para formato ZIP. Utiliza cifrado AES-256.")
        self.chk_multi_password.toggled.connect(self._on_multi_password_toggled)
        opts_layout.addWidget(self.chk_multi_password, 2, 0, 1, 2)

        self.txt_multi_password = QLineEdit()
        self.txt_multi_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_multi_password.setPlaceholderText("Contraseña del ZIP")
        self.txt_multi_password.setEnabled(False)
        opts_layout.addWidget(self.txt_multi_password, 3, 0, 1, 2)
        self.cmb_multi_format.currentTextChanged.connect(self._on_multi_format_changed)

        # --- 3 columnas: Perfiles | Carpetas | Opciones ---
        row_top = QHBoxLayout()
        row_top.addWidget(grp_profiles, stretch=2)
        row_top.addWidget(grp_folders, stretch=2)
        row_top.addWidget(grp_opts, stretch=1)
        form_layout.addLayout(row_top)

        # --- Exclusiones ---
        grp_excl = QGroupBox("Exclusiones comunes (editables, una por línea)")
        excl_layout = QVBoxLayout(grp_excl)
        self.txt_multi_exclusions = QTextEdit()
        self.txt_multi_exclusions.setPlainText("\n".join(self._controller.default_exclusions()))
        excl_layout.addWidget(self.txt_multi_exclusions)
        form_layout.addWidget(grp_excl)

        # --- Destino ---
        row_dest = QHBoxLayout()
        lbl_output = QLabel("Archivo de &salida:")
        self.txt_multi_output = QLineEdit()
        self.txt_multi_output.setPlaceholderText("Ruta donde se guardará el archivo comprimido")
        lbl_output.setBuddy(self.txt_multi_output)
        row_dest.addWidget(lbl_output)
        row_dest.addWidget(self.txt_multi_output)
        btn_browse = QPushButton("E&xaminar...")
        btn_browse.setToolTip("Seleccionar ubicación y nombre del backup")
        btn_browse.clicked.connect(self._browse_multi_output)
        row_dest.addWidget(btn_browse)
        form_layout.addLayout(row_dest)

        layout.addWidget(self.multi_content)

        # --- Progreso ---
        self.prog_multi = ProgressBarWithCenteredText("progressBackup")
        layout.addWidget(self.prog_multi)

        # --- Log ---
        self.log_multi = QTextEdit()
        self.log_multi.setObjectName("logBackup")
        self.log_multi.setReadOnly(True)
        self.log_multi.setPlaceholderText("Log de operación...")
        self.log_multi.setMinimumHeight(120)
        layout.addWidget(self.log_multi)

        # --- Botones log ---
        row_log_btns = QHBoxLayout()
        btn_clear_multi = QPushButton("Limpiar &log")
        btn_clear_multi.clicked.connect(self.log_multi.clear)
        row_log_btns.addWidget(btn_clear_multi)
        btn_save_multi = QPushButton("&Guardar log...")
        btn_save_multi.clicked.connect(lambda: self._save_log(self.log_multi))
        row_log_btns.addWidget(btn_save_multi)
        row_log_btns.addStretch()
        layout.addLayout(row_log_btns)

        # --- Botones acción ---
        row_buttons = QHBoxLayout()
        self.btn_start_multi = QPushButton("&Iniciar Backup Múltiple")
        self.btn_start_multi.setToolTip("Comenzar el backup de los perfiles seleccionados")
        self.btn_start_multi.clicked.connect(self._start_multi_backup)
        row_buttons.addWidget(self.btn_start_multi)
        self.btn_cancel_multi = QPushButton("&Cancelar")
        self.btn_cancel_multi.setEnabled(False)
        self.btn_cancel_multi.setToolTip("Cancelar la operación en curso")
        self.btn_cancel_multi.clicked.connect(self.cancel_multi_backup_requested)
        row_buttons.addWidget(self.btn_cancel_multi)
        row_buttons.addStretch()
        layout.addLayout(row_buttons)

        return widget

    # ------------------------------------------------------------------
    # Restore tab
    # ------------------------------------------------------------------
    def _build_restore_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        self.restore_content = QWidget()
        form_layout = QVBoxLayout(self.restore_content)
        form_layout.setContentsMargins(0, 0, 0, 0)

        row1 = QHBoxLayout()
        lbl_backup = QLabel("Archivo de &backup:")
        self.txt_backup_file = QLineEdit()
        self.txt_backup_file.setPlaceholderText("Selecciona el archivo de backup (.zip o .tar.gz)")
        lbl_backup.setBuddy(self.txt_backup_file)
        row1.addWidget(lbl_backup)
        row1.addWidget(self.txt_backup_file)
        btn_browse = QPushButton("E&xaminar...")
        btn_browse.setToolTip("Seleccionar archivo de backup")
        btn_browse.clicked.connect(self._browse_backup)
        row1.addWidget(btn_browse)
        form_layout.addLayout(row1)

        row2 = QHBoxLayout()
        lbl_target = QLabel("Perfil &destino:")
        self.cmb_restore_profile = QComboBox()
        self.cmb_restore_profile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lbl_target.setBuddy(self.cmb_restore_profile)
        row2.addWidget(lbl_target)
        row2.addWidget(self.cmb_restore_profile)
        form_layout.addLayout(row2)

        row_fmt = QHBoxLayout()
        lbl_rfmt = QLabel("&Formato:")
        self.cmb_restore_format = QComboBox()
        self.cmb_restore_format.addItems(["zip", "tar.gz"])
        lbl_rfmt.setBuddy(self.cmb_restore_format)
        row_fmt.addWidget(lbl_rfmt)
        row_fmt.addWidget(self.cmb_restore_format)
        form_layout.addLayout(row_fmt)

        grp_info = QGroupBox("Información del backup")
        info_layout = QGridLayout(grp_info)
        self.lbl_info_user = QLabel("Usuario: —")
        self.lbl_info_domain = QLabel("Dominio: —")
        self.lbl_info_path = QLabel("Ruta origen: —")
        self.lbl_info_date = QLabel("Fecha: —")
        info_layout.addWidget(self.lbl_info_user, 0, 0)
        info_layout.addWidget(self.lbl_info_domain, 0, 1)
        info_layout.addWidget(self.lbl_info_path, 1, 0)
        info_layout.addWidget(self.lbl_info_date, 1, 1)
        form_layout.addWidget(grp_info)

        self.chk_restore_ntuser = QCheckBox("Reemplazar &NTUSER.DAT del perfil destino con el del backup")
        self.chk_restore_ntuser.setEnabled(False)
        self.chk_restore_ntuser.setToolTip(
            "Sobrescribe el hive de registro del perfil destino con el extraído del backup. "
            "Requiere que el usuario destino no tenga sesión iniciada."
        )
        form_layout.addWidget(self.chk_restore_ntuser)

        layout.addWidget(self.restore_content)

        self.prog_restore = ProgressBarWithCenteredText("progressRestore")
        layout.addWidget(self.prog_restore)

        self.log_restore = QTextEdit()
        self.log_restore.setObjectName("logRestore")
        self.log_restore.setReadOnly(True)
        self.log_restore.setPlaceholderText("Log de operación...")
        self.log_restore.setMinimumHeight(120)
        layout.addWidget(self.log_restore)

        row_log_btns = QHBoxLayout()
        btn_clear_restore = QPushButton("Limpiar &log")
        btn_clear_restore.clicked.connect(self.log_restore.clear)
        row_log_btns.addWidget(btn_clear_restore)
        btn_save_restore = QPushButton("&Guardar log...")
        btn_save_restore.clicked.connect(lambda: self._save_log(self.log_restore))
        row_log_btns.addWidget(btn_save_restore)
        row_log_btns.addStretch()
        layout.addLayout(row_log_btns)

        row_buttons = QHBoxLayout()
        self.btn_start_restore = QPushButton("&Iniciar Restore")
        self.btn_start_restore.setToolTip("Comenzar el proceso de restauración")
        self.btn_start_restore.clicked.connect(self._start_restore)
        row_buttons.addWidget(self.btn_start_restore)
        self.btn_cancel_restore = QPushButton("&Cancelar")
        self.btn_cancel_restore.setEnabled(False)
        self.btn_cancel_restore.setToolTip("Cancelar la operación en curso")
        self.btn_cancel_restore.clicked.connect(self.cancel_restore_requested)
        row_buttons.addWidget(self.btn_cancel_restore)
        row_buttons.addStretch()
        layout.addLayout(row_buttons)

        return widget

    # ------------------------------------------------------------------
    # Profile loading
    # ------------------------------------------------------------------
    def _load_profiles(self):
        profiles = self._controller.list_profiles()
        self.cmb_profile.clear()
        self.cmb_restore_profile.clear()
        self._clear_multi_profile_checks()
        for p in profiles:
            domain = self._controller.get_profile_domain_hint(p)
            display = f"{domain}\\{p.name}"
            self.cmb_profile.addItem(display, str(p))
            self.cmb_restore_profile.addItem(display, str(p))
            self._add_multi_profile_check(p, display)

    # ------------------------------------------------------------------
    # Multi-Backup helpers
    # ------------------------------------------------------------------
    def _clear_multi_profile_checks(self):
        for chk in self.multi_profile_checks:
            self.multi_profile_layout.removeWidget(chk)
            chk.deleteLater()
        self.multi_profile_checks.clear()

    def _add_multi_profile_check(self, profile_path: Path, display: str):
        chk = QCheckBox(display)
        chk.setProperty("profile_path", str(profile_path))
        self.multi_profile_layout.addWidget(chk)
        self.multi_profile_checks.append(chk)

    def _populate_multi_folder_checks(self, grid: QGridLayout):
        from core import COMMON_FOLDERS
        for i, (folder, label) in enumerate(COMMON_FOLDERS):
            chk = QCheckBox(f"{label}  ({folder})")
            chk.setChecked(True)
            chk.setProperty("folder", folder)
            grid.addWidget(chk, i, 0)
            self.multi_folder_checks.append(chk)

    def _on_multi_format_changed(self, text: str):
        is_zip = text == "zip"
        self.chk_multi_password.setEnabled(is_zip)
        if not is_zip:
            self.chk_multi_password.setChecked(False)
            self.txt_multi_password.clear()

    def _on_multi_password_toggled(self, checked: bool):
        self.txt_multi_password.setEnabled(checked)
        if not checked:
            self.txt_multi_password.clear()

    def _browse_multi_output(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar backup múltiple", "perfiles_backup.zip",
            "Archivos ZIP (*.zip);;Archivos tar.gz (*.tar.gz)"
        )
        if path:
            self.txt_multi_output.setText(path)
            if path.endswith(".tar.gz"):
                self.cmb_multi_format.setCurrentText("tar.gz")
            else:
                self.cmb_multi_format.setCurrentText("zip")

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------
    def closeEvent(self, event):
        if self._controller.is_busy():
            reply = QMessageBox.question(
                self,
                "Confirmar salida",
                "Hay una operación en curso. ¿Salir de todos modos?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._controller.cancel_all()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _append_log(self, text_edit: QTextEdit, message: str):
        text_edit.append(message)
        # Limitar a ~500 líneas para evitar consumo excesivo de memoria
        plain = text_edit.toPlainText()
        lines = plain.splitlines()
        if len(lines) > 500:
            new_text = "\n".join(lines[-400:])
            text_edit.setPlainText(new_text)
            # Mantener scroll abajo
            scrollbar = text_edit.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    def _save_log(self, text_edit: QTextEdit):
        path, _ = QFileDialog.getSaveFileName(self, "Guardar log", "log.txt", "Texto (*.txt)")
        if path:
            try:
                Path(path).write_text(text_edit.toPlainText(), encoding="utf-8")
                self.statusBar().showMessage(f"Log guardado en {path}", 5000)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"No se pudo guardar el log:\n{e}")

    # ------------------------------------------------------------------
    # Backup slots
    # ------------------------------------------------------------------
    def _on_backup_progress(self, pct: int, filename: str):
        self.prog_backup.setValue(pct)
        self.prog_multi.setValue(pct)

    def _on_backup_log(self, msg: str):
        self._append_log(self.log_backup, msg)
        self._append_log(self.log_multi, msg)

    def _on_backup_finished(self, ok: bool):
        self.backup_content.setEnabled(True)
        self.btn_start_backup.setEnabled(True)
        self.btn_cancel_backup.setEnabled(False)
        self.prog_backup.setValue(100 if ok else self.prog_backup.value())

        self.multi_content.setEnabled(True)
        self.btn_start_multi.setEnabled(True)
        self.btn_cancel_multi.setEnabled(False)
        self.prog_multi.setValue(100 if ok else self.prog_multi.value())

        if ok:
            self.statusBar().showMessage("Backup completado correctamente.", 5000)
            self._on_show_info("Backup completado correctamente.")
        else:
            self.statusBar().showMessage("Backup finalizado con errores.", 5000)
            self._on_show_info("Backup finalizado con errores (revisa el log).")

    # ------------------------------------------------------------------
    # Restore slots
    # ------------------------------------------------------------------
    def _on_restore_progress(self, pct: int, filename: str):
        self.prog_restore.setValue(pct)

    def _on_restore_log(self, msg: str):
        self._append_log(self.log_restore, msg)

    def _on_restore_finished(self, ok: bool):
        self.restore_content.setEnabled(True)
        self.btn_start_restore.setEnabled(True)
        self.btn_cancel_restore.setEnabled(False)
        self.prog_restore.setValue(100 if ok else self.prog_restore.value())
        if ok:
            self.statusBar().showMessage("Restore completado correctamente.", 5000)
            self._on_show_info("Restore completado correctamente.")
            # Preparación de dominio si aplica
            self._maybe_prepare_domain_profile()
        else:
            self.statusBar().showMessage("Restore finalizado con errores.", 5000)
            self._on_show_info("Restore finalizado con errores (revisa el log).")

    def _maybe_prepare_domain_profile(self):
        backup = getattr(self, "_last_restore_backup", None)
        fmt = getattr(self, "_last_restore_fmt", None)
        if not backup or not fmt:
            return
        info = self._controller.read_profile_info(backup, fmt)
        if not info:
            return
        domain = info.get("domain", "")
        username = info.get("username", "")
        if not domain:
            return
        reply = QMessageBox.question(
            self,
            "Preparar perfil de dominio",
            f"El backup pertenece al dominio {domain}\\{username}.\n\n"
            f"¿Deseas conectar el perfil al dominio y aplicar los permisos necesarios?\n\n"
            f"Requiere privilegios de administrador.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            idx = self.cmb_restore_profile.currentIndex()
            if idx >= 0:
                target = Path(self.cmb_restore_profile.itemData(idx))
                self._controller.apply_domain_preparation(backup, target, fmt)

    # ------------------------------------------------------------------
    # General slots
    # ------------------------------------------------------------------
    def _on_show_error(self, msg: str):
        QMessageBox.critical(self, "Error", msg)

    def _on_show_info(self, msg: str):
        # Mensajes no críticos se muestran en la barra de estado; solo usar diálogo
        # si es una acción finalizada y no hay operación en curso (evita modal intrusivo)
        if not self._controller.is_busy():
            self.statusBar().showMessage(msg, 5000)

    def _on_busy_changed(self, busy: bool):
        if busy:
            self.statusBar().showMessage("Operación en curso...")
        else:
            self.statusBar().showMessage("Listo")

    # ------------------------------------------------------------------
    # Backup UI logic
    # ------------------------------------------------------------------
    def _on_format_changed(self, text: str):
        is_zip = text == "zip"
        self.chk_password.setEnabled(is_zip)
        if not is_zip:
            self.chk_password.setChecked(False)
            self.txt_password.clear()

    def _on_password_toggled(self, checked: bool):
        self.txt_password.setEnabled(checked)
        if not checked:
            self.txt_password.clear()

    def _on_offline_toggled(self, checked: bool):
        self.cmb_profile.setEnabled(not checked)
        self.txt_offline_path.setEnabled(checked)
        self.btn_browse_offline.setEnabled(checked)
        self.txt_username.setEnabled(checked)
        self.txt_domain.setEnabled(checked)
        self.chk_ntuser.setEnabled(checked)
        self.txt_ntuser_path.setEnabled(checked)
        self.btn_browse_ntuser.setEnabled(checked)
        if checked:
            self.chk_registry.setChecked(False)
            self.chk_registry.setEnabled(False)
            self._clear_folder_checks()
        else:
            self.chk_registry.setEnabled(True)
            self.chk_registry.setChecked(True)
            self.chk_ntuser.setChecked(False)
            self.txt_ntuser_path.clear()
            self._on_profile_changed()

    def _clear_folder_checks(self):
        for chk in self.folder_checks:
            self.grid_folders.removeWidget(chk)
            chk.deleteLater()
        self.folder_checks.clear()

    def _on_profile_changed(self):
        self._clear_folder_checks()
        idx = self.cmb_profile.currentIndex()
        if idx < 0:
            return
        path = Path(self.cmb_profile.itemData(idx))
        self._populate_folder_checks(path)

    def _populate_folder_checks(self, path: Path):
        row = 0
        folders = self._controller.get_profile_folders(path)
        for folder, label, p in folders:
            chk = QCheckBox(f"{label}  ({folder})")
            chk.setChecked(True)
            chk.setProperty("folder", folder)
            self.grid_folders.addWidget(chk, row, 0)
            self.folder_checks.append(chk)
            row += 1

        extra_folders = self._controller.get_extra_profile_folders(path)
        if extra_folders:
            sep = QLabel("<i>Carpetas adicionales detectadas:</i>")
            self.grid_folders.addWidget(sep, row, 0)
            row += 1
            for folder, label, p in extra_folders:
                chk = QCheckBox(f"{label}  ({folder})")
                chk.setChecked(False)
                chk.setProperty("folder", folder)
                self.grid_folders.addWidget(chk, row, 0)
                self.folder_checks.append(chk)
                row += 1

    def _browse_offline_path(self):
        path = QFileDialog.getExistingDirectory(self, "Seleccionar carpeta del perfil offline")
        if path:
            self.txt_offline_path.setText(path)
            p = Path(path)
            if self._controller.validate_profile_folder(p):
                self.txt_username.setText(p.name)
                self._clear_folder_checks()
                self._populate_folder_checks(p)
            else:
                QMessageBox.warning(
                    self, "Advertencia",
                    "La carpeta seleccionada no parece un perfil de Windows típico "
                    "(no se encontró NTUSER.DAT, AppData, Desktop ni Documents). "
                    "Asegúrate de haber seleccionado la carpeta correcta del usuario."
                )
            ntuser = p / "NTUSER.DAT"
            if ntuser.exists():
                self.txt_ntuser_path.setText(str(ntuser))
                self.chk_ntuser.setChecked(True)
            else:
                self.txt_ntuser_path.clear()
                self.chk_ntuser.setChecked(False)

    def _browse_ntuser(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar NTUSER.DAT", "",
            "Hive de registro (NTUSER.DAT)"
        )
        if path:
            self.txt_ntuser_path.setText(path)
            self.chk_ntuser.setChecked(True)

    def _browse_output(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar backup", "perfil_backup.zip",
            "Archivos ZIP (*.zip);;Archivos tar.gz (*.tar.gz)"
        )
        if path:
            self.txt_output.setText(path)
            if path.endswith(".tar.gz"):
                self.cmb_format.setCurrentText("tar.gz")
            else:
                self.cmb_format.setCurrentText("zip")

    def _start_backup(self):
        offline = self.chk_offline.isChecked()

        if offline:
            raw_path = self.txt_offline_path.text().strip()
            if not raw_path:
                self._on_show_error("Selecciona la carpeta del perfil offline.")
                return
            profile_path = Path(raw_path)
            if not profile_path.exists():
                self._on_show_error("La carpeta seleccionada no existe.")
                return
            if not self._controller.validate_profile_folder(profile_path):
                reply = QMessageBox.question(
                    self, "Confirmar",
                    "La carpeta no parece un perfil de Windows estándar. ¿Continuar de todos modos?"
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
            username = self.txt_username.text().strip() or profile_path.name
            domain = self.txt_domain.text().strip()
        else:
            idx = self.cmb_profile.currentIndex()
            if idx < 0:
                self._on_show_error("Selecciona un perfil de origen.")
                return
            profile_path = Path(self.cmb_profile.itemData(idx))
            username = self.cmb_profile.currentText()
            domain = ""

        output = self.txt_output.text().strip()
        if not output:
            self._on_show_error("Selecciona un archivo de salida.")
            return

        selected = [chk.property("folder") for chk in self.folder_checks if chk.isChecked()]
        if not selected:
            self._on_show_error("Selecciona al menos una carpeta.")
            return

        ntuser_path = None
        if offline and self.chk_ntuser.isChecked():
            raw_ntuser = self.txt_ntuser_path.text().strip()
            if raw_ntuser:
                ntuser_path = Path(raw_ntuser)

        fmt = self.cmb_format.currentText()
        try:
            level = int(self.spn_level.currentText())
        except ValueError:
            level = 6
        exclusions = [line.strip() for line in self.txt_exclusions.toPlainText().splitlines() if line.strip()]
        include_reg = self.chk_registry.isChecked()

        password = None
        if fmt == "zip" and self.chk_password.isChecked():
            pwd = self.txt_password.text().strip()
            if not pwd:
                self._on_show_error("Introduce una contraseña o desmarca la opción de protección.")
                return
            password = pwd

        self.log_backup.clear()
        self.prog_backup.setValue(0)
        self.backup_content.setEnabled(False)
        self.btn_start_backup.setEnabled(False)
        self.btn_cancel_backup.setEnabled(True)

        self.request_backup.emit({
            "profile_path": profile_path,
            "selected_folders": selected,
            "output_file": Path(output),
            "fmt": fmt,
            "comp_level": level,
            "exclusions": exclusions,
            "include_registry": include_reg,
            "username": username,
            "domain": domain,
            "ntuser_dat_path": ntuser_path,
            "password": password,
        })

    def _start_multi_backup(self):
        selected_profiles = []
        for chk in self.multi_profile_checks:
            if chk.isChecked():
                selected_profiles.append(Path(chk.property("profile_path")))

        if not selected_profiles:
            self._on_show_error("Selecciona al menos un perfil.")
            return

        selected_folders = [chk.property("folder") for chk in self.multi_folder_checks if chk.isChecked()]
        if not selected_folders:
            self._on_show_error("Selecciona al menos una carpeta común.")
            return

        output = self.txt_multi_output.text().strip()
        if not output:
            self._on_show_error("Selecciona un archivo de salida.")
            return

        fmt = self.cmb_multi_format.currentText()
        try:
            level = int(self.spn_multi_level.currentText())
        except ValueError:
            level = 6
        exclusions = [line.strip() for line in self.txt_multi_exclusions.toPlainText().splitlines() if line.strip()]

        password = None
        if fmt == "zip" and self.chk_multi_password.isChecked():
            pwd = self.txt_multi_password.text().strip()
            if not pwd:
                self._on_show_error("Introduce una contraseña o desmarca la opción de protección.")
                return
            password = pwd

        profiles_data = []
        for p in selected_profiles:
            domain = self._controller.get_profile_domain_hint(p)
            profiles_data.append((p, p.name, domain))

        self.log_multi.clear()
        self.prog_multi.setValue(0)
        self.multi_content.setEnabled(False)
        self.btn_start_multi.setEnabled(False)
        self.btn_cancel_multi.setEnabled(True)

        self.request_multi_backup.emit({
            "profiles": profiles_data,
            "selected_folders": selected_folders,
            "output_file": Path(output),
            "fmt": fmt,
            "comp_level": level,
            "exclusions": exclusions,
            "password": password,
        })

    # ------------------------------------------------------------------
    # Restore UI logic
    # ------------------------------------------------------------------
    def _browse_backup(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar backup", "",
            "Archivos ZIP (*.zip);;Archivos tar.gz (*.tar.gz)"
        )
        if path:
            self.txt_backup_file.setText(path)
            fmt = "tar.gz" if path.endswith(".tar.gz") else "zip"
            self.cmb_restore_format.setCurrentText(fmt)
            has_ntuser = self._controller.backup_contains_ntuser(Path(path), fmt)
            self.chk_restore_ntuser.setEnabled(has_ntuser)
            self.chk_restore_ntuser.setChecked(has_ntuser)
            self._update_restore_info(Path(path), fmt)
            # Detectar encriptación solo en ZIP
            self._last_backup_password = None
            if fmt == "zip" and self._controller.is_zip_encrypted(Path(path)):
                self._on_show_info("El ZIP está protegido con contraseña. Se solicitará antes del restore.")

    def _update_restore_info(self, backup_file: Path, fmt: str):
        info = self._controller.read_profile_info(backup_file, fmt)
        if info:
            self.lbl_info_user.setText(f"Usuario: {info.get('username', '—')}")
            self.lbl_info_domain.setText(f"Dominio: {info.get('domain', '—') or '—'}")
            self.lbl_info_path.setText(f"Ruta origen: {info.get('source_path', '—')}")
            ts = info.get('timestamp', '—')
            self.lbl_info_date.setText(f"Fecha: {ts}")
        else:
            self.lbl_info_user.setText("Usuario: —")
            self.lbl_info_domain.setText("Dominio: —")
            self.lbl_info_path.setText("Ruta origen: —")
            self.lbl_info_date.setText("Fecha: —")

    def _start_restore(self):
        backup = self.txt_backup_file.text().strip()
        if not backup or not Path(backup).exists():
            self._on_show_error("Archivo de backup no válido.")
            return
        idx = self.cmb_restore_profile.currentIndex()
        if idx < 0:
            self._on_show_error("Selecciona un perfil destino.")
            return
        target = Path(self.cmb_restore_profile.itemData(idx))
        fmt = self.cmb_restore_format.currentText()

        # Solicitar contraseña si el ZIP está encriptado
        password = None
        if fmt == "zip" and self._controller.is_zip_encrypted(Path(backup)):
            pwd, ok = QInputDialog.getText(
                self, "Contraseña requerida",
                "El backup está protegido con contraseña.\nIntroduce la contraseña:",
                QLineEdit.EchoMode.Password
            )
            if not ok or not pwd:
                self._on_show_error("Se requiere contraseña para desencriptar el backup.")
                return
            password = pwd

        reply = QMessageBox.question(
            self, "Confirmar",
            f"Se sobrescribirán archivos en {target}.\n¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        replace_ntuser = self.chk_restore_ntuser.isChecked()

        self._last_restore_backup = Path(backup)
        self._last_restore_fmt = fmt

        self.log_restore.clear()
        self.prog_restore.setValue(0)
        self.restore_content.setEnabled(False)
        self.btn_start_restore.setEnabled(False)
        self.btn_cancel_restore.setEnabled(True)

        self.request_restore.emit({
            "backup_file": Path(backup),
            "target_profile": target,
            "fmt": fmt,
            "replace_ntuser": replace_ntuser,
            "password": password,
        })


