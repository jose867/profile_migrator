from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from pathlib import Path
from core import (
    list_profiles, validate_profile_folder, backup_contains_ntuser, read_profile_info,
    get_profile_folders, get_extra_profile_folders, get_profile_domain_hint, prepare_domain_profile, is_zip_encrypted,
    FORMAT_ZIP, FORMAT_TAR_GZ, DEFAULT_EXCLUSIONS
)
from workers import BackupThread, RestoreThread, MultipleBackupThread


class ProfileController(QObject):
    # Signals -> View
    backup_progress = pyqtSignal(int, str)
    backup_log = pyqtSignal(str)
    backup_finished = pyqtSignal(bool)
    restore_progress = pyqtSignal(int, str)
    restore_log = pyqtSignal(str)
    restore_finished = pyqtSignal(bool)
    show_error = pyqtSignal(str)
    show_info = pyqtSignal(str)
    busy_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread_backup: BackupThread | None = None
        self._thread_multi_backup: MultipleBackupThread | None = None
        self._thread_restore: RestoreThread | None = None
        self._busy = False

    def is_busy(self) -> bool:
        return self._busy

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.busy_changed.emit(busy)

    @pyqtSlot(dict)
    def start_backup(self, data: dict):
        if self._busy:
            self.show_error.emit("Ya hay una operación en curso.")
            return
        self._set_busy(True)

        self._thread_backup = BackupThread(
            profile_path=data["profile_path"],
            selected_folders=data["selected_folders"],
            output_file=data["output_file"],
            fmt=data["fmt"],
            comp_level=data["comp_level"],
            exclusions=data["exclusions"],
            include_registry=data["include_registry"],
            username=data.get("username"),
            domain=data.get("domain"),
            ntuser_dat_path=data.get("ntuser_dat_path"),
            password=data.get("password"),
            parent=self,
        )
        self._thread_backup.progress.connect(self.backup_progress)
        self._thread_backup.log.connect(self.backup_log)
        self._thread_backup.finished_ok.connect(self._on_backup_finished)
        self._thread_backup.start()

    @pyqtSlot()
    def cancel_backup(self):
        if self._thread_backup and self._thread_backup.isRunning():
            self._thread_backup.cancel()
            self.backup_log.emit("Cancelando backup...")

    @pyqtSlot(dict)
    def start_multiple_backup(self, data: dict):
        if self._busy:
            self.show_error.emit("Ya hay una operación en curso.")
            return
        self._set_busy(True)

        self._thread_multi_backup = MultipleBackupThread(
            profiles=data["profiles"],
            selected_folders=data["selected_folders"],
            output_file=data["output_file"],
            fmt=data["fmt"],
            comp_level=data["comp_level"],
            exclusions=data["exclusions"],
            password=data.get("password"),
            parent=self,
        )
        self._thread_multi_backup.progress.connect(self.backup_progress)
        self._thread_multi_backup.log.connect(self.backup_log)
        self._thread_multi_backup.finished_ok.connect(self._on_multi_backup_finished)
        self._thread_multi_backup.start()

    @pyqtSlot()
    def cancel_multiple_backup(self):
        if self._thread_multi_backup and self._thread_multi_backup.isRunning():
            self._thread_multi_backup.cancel()
            self.backup_log.emit("Cancelando backup múltiple...")

    def _on_multi_backup_finished(self, ok: bool):
        self._set_busy(False)
        self.backup_finished.emit(ok)
        self._thread_multi_backup = None

    def _on_backup_finished(self, ok: bool):
        self._set_busy(False)
        self.backup_finished.emit(ok)
        self._thread_backup = None

    @pyqtSlot(dict)
    def start_restore(self, data: dict):
        if self._busy:
            self.show_error.emit("Ya hay una operación en curso.")
            return
        self._set_busy(True)

        self._thread_restore = RestoreThread(
            backup_file=data["backup_file"],
            target_profile=data["target_profile"],
            fmt=data["fmt"],
            replace_ntuser=data.get("replace_ntuser", False),
            password=data.get("password"),
            parent=self,
        )
        self._thread_restore.progress.connect(self.restore_progress)
        self._thread_restore.log.connect(self.restore_log)
        self._thread_restore.finished_ok.connect(self._on_restore_finished)
        self._thread_restore.start()

    @pyqtSlot()
    def cancel_restore(self):
        if self._thread_restore and self._thread_restore.isRunning():
            self._thread_restore.cancel()
            self.restore_log.emit("Cancelando restore...")

    def _on_restore_finished(self, ok: bool):
        self._set_busy(False)
        self.restore_finished.emit(ok)
        self._thread_restore = None

    def cancel_all(self):
        self.cancel_backup()
        self.cancel_multiple_backup()
        self.cancel_restore()
        if self._thread_backup:
            self._thread_backup.wait(3000)
        if self._thread_multi_backup:
            self._thread_multi_backup.wait(3000)
        if self._thread_restore:
            self._thread_restore.wait(3000)

    def list_profiles(self):
        return list_profiles()

    def validate_profile_folder(self, path: Path) -> bool:
        return validate_profile_folder(path)

    def backup_contains_ntuser(self, backup_file: Path, fmt: str) -> bool:
        return backup_contains_ntuser(backup_file, fmt)

    def read_profile_info(self, backup_file: Path, fmt: str):
        return read_profile_info(backup_file, fmt)

    def default_exclusions(self) -> list:
        return DEFAULT_EXCLUSIONS.copy()

    def get_profile_folders(self, path):
        return get_profile_folders(path)

    def get_extra_profile_folders(self, path):
        return get_extra_profile_folders(path)

    def get_profile_domain_hint(self, path: Path) -> str:
        return get_profile_domain_hint(path)

    def is_zip_encrypted(self, backup_file: Path) -> bool:
        return is_zip_encrypted(backup_file)

    def apply_domain_preparation(self, backup_file: Path, target_profile: Path, fmt: str) -> bool:
        """
        Lee ProfileInfo.json del backup y, si el perfil pertenecía a un dominio,
        ejecuta la preparación de permisos. Devuelve True si se aplicó.
        """
        info = read_profile_info(backup_file, fmt)
        if not info:
            self.restore_log.emit("No se encontró ProfileInfo.json; no se puede determinar el dominio.")
            return False

        domain = info.get("domain", "")
        username = info.get("username", target_profile.name)

        if not domain:
            self.restore_log.emit("El backup no indica dominio; omitiendo preparación.")
            return False

        self.restore_log.emit(f"Detectado perfil de dominio: {domain}\\{username}")
        ok = prepare_domain_profile(
            target_profile_path=target_profile,
            username=username,
            domain=domain,
            on_log=lambda msg: self.restore_log.emit(msg),
        )
        return ok
