from PyQt6.QtCore import QThread, pyqtSignal
from core import backup_profile, restore_profile, backup_multiple_profiles


class MultipleBackupThread(QThread):
    progress = pyqtSignal(int, str)
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(bool)

    def __init__(self, profiles, selected_folders, output_file, fmt, comp_level,
                 exclusions, password=None, parent=None):
        super().__init__(parent)
        self.profiles = profiles
        self.selected_folders = selected_folders
        self.output_file = output_file
        self.fmt = fmt
        self.comp_level = comp_level
        self.exclusions = exclusions
        self.password = password
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        ok = backup_multiple_profiles(
            self.profiles,
            self.selected_folders,
            self.output_file,
            self.fmt,
            self.comp_level,
            self.exclusions,
            on_progress=lambda p, f: self.progress.emit(p, f),
            on_log=lambda msg: self.log.emit(msg),
            password=self.password,
            cancel_check=lambda: self._cancelled,
        )
        self.finished_ok.emit(ok)


class BackupThread(QThread):
    progress = pyqtSignal(int, str)
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(bool)

    def __init__(self, profile_path, selected_folders, output_file, fmt, comp_level,
                 exclusions, include_registry, username=None, domain=None,
                 ntuser_dat_path=None, password=None, parent=None):
        super().__init__(parent)
        self.profile_path = profile_path
        self.selected_folders = selected_folders
        self.output_file = output_file
        self.fmt = fmt
        self.comp_level = comp_level
        self.exclusions = exclusions
        self.include_registry = include_registry
        self.username = username
        self.domain = domain
        self.ntuser_dat_path = ntuser_dat_path
        self.password = password
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        ok = backup_profile(
            self.profile_path,
            self.selected_folders,
            self.output_file,
            self.fmt,
            self.comp_level,
            self.exclusions,
            self.include_registry,
            on_progress=lambda p, f: self.progress.emit(p, f),
            on_log=lambda msg: self.log.emit(msg),
            username=self.username,
            domain=self.domain,
            ntuser_dat_path=self.ntuser_dat_path,
            cancel_check=lambda: self._cancelled,
            password=self.password,
        )
        self.finished_ok.emit(ok)


class RestoreThread(QThread):
    progress = pyqtSignal(int, str)
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(bool)

    def __init__(self, backup_file, target_profile, fmt, replace_ntuser=False, password=None, parent=None):
        super().__init__(parent)
        self.backup_file = backup_file
        self.target_profile = target_profile
        self.fmt = fmt
        self.replace_ntuser = replace_ntuser
        self.password = password
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        ok = restore_profile(
            self.backup_file,
            self.target_profile,
            self.fmt,
            on_progress=lambda p, f: self.progress.emit(p, f),
            on_log=lambda msg: self.log.emit(msg),
            replace_ntuser=self.replace_ntuser,
            cancel_check=lambda: self._cancelled,
            password=self.password,
        )
        self.finished_ok.emit(ok)
