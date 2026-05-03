import os
import io
import json
import zipfile
import tarfile
import shutil
import subprocess
import tempfile
import fnmatch
import datetime
import socket
from pathlib import Path
from typing import List, Callable, Optional

try:
    import pyzipper
except Exception:
    pyzipper = None

DEFAULT_PROFILE_ROOT = Path(os.environ.get("SystemDrive", "C:")) / "Users"


def get_computer_name() -> str:
    """Devuelve el nombre del equipo (hostname)."""
    return socket.gethostname()


def get_profile_domain_hint(profile_path: Path) -> str:
    """
    Devuelve el dominio o hostname asociado al perfil.
    En Windows, USERDOMAIN contiene el dominio de logon actual
    (o el nombre del equipo si es una cuenta local).
    """
    domain = os.environ.get("USERDOMAIN", "")
    if domain:
        return domain.upper()
    return get_computer_name().upper()


COMMON_FOLDERS = [
    ("Desktop", "Escritorio"),
    ("Documents", "Documentos"),
    ("Downloads", "Descargas"),
    ("Pictures", "Imágenes"),
    ("Music", "Música"),
    ("Videos", "Videos"),
    ("AppData/Roaming", "AppData/Roaming (configuraciones)"),
    ("AppData/Local", "AppData/Local (datos locales)"),
    ("Favorites", "Favoritos"),
    ("Contacts", "Contactos"),
    ("Links", "Enlaces"),
    ("Saved Games", "Juegos guardados"),
    ("Searches", "Búsquedas"),
]

def get_extra_profile_folders(profile_path: Path) -> List[tuple]:
    """Devuelve carpetas adicionales en la raíz del perfil que no están en COMMON_FOLDERS."""
    known = {folder for folder, _ in COMMON_FOLDERS}
    result = []
    if not profile_path.exists() or not profile_path.is_dir():
        return result
    for entry in profile_path.iterdir():
        if entry.is_dir() and entry.name not in known and not entry.name.startswith("."):
            result.append((entry.name, entry.name, entry))
    return sorted(result, key=lambda t: t[0].lower())


DEFAULT_EXCLUSIONS = [
    "*.tmp",
    "Thumbs.db",
    "desktop.ini",
    "NTUSER.DAT",
    "NTUSER.DAT*",
    "UsrClass.dat",
    "AppData/Local/Temp/*",
    "AppData/Local/Microsoft/Windows/INetCache/*",
    "AppData/Local/Microsoft/Windows/Explorer/thumbcache*.db",
]

FORMAT_ZIP = "zip"
FORMAT_TAR_GZ = "tar.gz"
SUPPORTED_FORMATS = [FORMAT_ZIP, FORMAT_TAR_GZ]
DEFAULT_COMPRESSION_LEVEL = 6


_SKIP_PROFILE_NAMES = frozenset({
    "Public", "Default", "Default User", "All Users",
    "NetworkService", "LocalService",
})


def list_profiles() -> List[Path]:
    """Lista los perfiles de usuario disponibles en C:/Users."""
    if not DEFAULT_PROFILE_ROOT.exists():
        return []
    profiles = []
    for entry in DEFAULT_PROFILE_ROOT.iterdir():
        try:
            if entry.is_dir() and not entry.name.startswith(".") and entry.name not in _SKIP_PROFILE_NAMES:
                profiles.append(entry)
        except (PermissionError, OSError):
            # Carpetas de sistema bloqueadas (junctions, etc.)
            continue
    return profiles


def validate_profile_folder(path: Path) -> bool:
    """Heurística para verificar si una carpeta parece un perfil Windows."""
    if not path.exists() or not path.is_dir():
        return False
    # Algunos indicadores típicos de perfil de usuario
    indicators = ["NTUSER.DAT", "AppData", "Desktop", "Documents"]
    for ind in indicators:
        if (path / ind).exists():
            return True
    return False


def get_profile_folders(profile_path: Path) -> List[tuple]:
    """Devuelve las carpetas comunes que existen dentro de un perfil."""
    result = []
    for folder, label in COMMON_FOLDERS:
        p = profile_path / folder
        if p.exists():
            result.append((folder, label, p))
    return result


def should_exclude(rel_path: str, patterns: List[str]) -> bool:
    """Verifica si una ruta relativa coincide con algún patrón de exclusión."""
    rel_path = rel_path.replace("\\", "/")
    for pattern in patterns:
        pattern = pattern.replace("\\", "/")
        if fnmatch.fnmatch(rel_path, pattern) or fnmatch.fnmatch(rel_path.lower(), pattern.lower()):
            return True
        if pattern.endswith("/*"):
            dir_pat = pattern[:-2]
            if rel_path.startswith(dir_pat + "/") or rel_path == dir_pat:
                return True
        if "**" in pattern:
            simple = pattern.replace("**", "")
            if simple.endswith("/"):
                if rel_path.startswith(simple) or "/" + simple in "/" + rel_path:
                    return True
    return False


def export_registry_hkcu(output_path: Path, on_log: Optional[Callable] = None) -> bool:
    """Exporta la rama HKCU del registro a un archivo .reg."""
    try:
        cmd = ["reg", "export", "HKCU", str(output_path), "/y"]
        subprocess.run(cmd, check=True, capture_output=True)
        if on_log:
            on_log("Registro HKCU exportado correctamente.")
        return True
    except Exception as e:
        if on_log:
            on_log(f"Error exportando registro: {e}")
        return False


def _collect_files(profile_path: Path, selected_folders: List[str], exclusions: List[str]):
    """Recopila archivos a respaldar y calcula total."""
    files_to_backup = []
    total_files = 0
    for folder_name in selected_folders:
        src = profile_path / folder_name
        if not src.exists():
            continue
        for root, dirs, files in os.walk(src):
            dirs_to_remove = []
            for d in dirs:
                rel_dir = str(Path(root) / d)
                rel = rel_dir.replace(str(profile_path), "").lstrip("\\/").replace("\\", "/") + "/"
                if should_exclude(rel, exclusions):
                    dirs_to_remove.append(d)
            for d in dirs_to_remove:
                dirs.remove(d)

            for file in files:
                file_path = Path(root) / file
                rel = str(file_path.relative_to(profile_path)).replace("\\", "/")
                if should_exclude(rel, exclusions):
                    continue
                total_files += 1
                files_to_backup.append((file_path, rel))
    return files_to_backup, total_files


def _add_profile_info_to_zip(zf: zipfile.ZipFile, info: dict):
    data = json.dumps(info, indent=2, ensure_ascii=False).encode("utf-8")
    zf.writestr("ProfileInfo.json", data)


def _add_profile_info_to_tar(tf: tarfile.TarFile, info: dict):
    data = json.dumps(info, indent=2, ensure_ascii=False).encode("utf-8")
    ti = tarfile.TarInfo(name="ProfileInfo.json")
    ti.size = len(data)
    ti.mtime = datetime.datetime.now().timestamp()
    tf.addfile(ti, io.BytesIO(data))


def backup_profile(
    profile_path: Path,
    selected_folders: List[str],
    output_file: Path,
    format_type: str,
    compression_level: int,
    exclusions: List[str],
    include_registry: bool,
    on_progress: Callable[[int, str], None],
    on_log: Callable[[str], None],
    username: Optional[str] = None,
    domain: Optional[str] = None,
    ntuser_dat_path: Optional[Path] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    password: Optional[str] = None,
) -> bool:
    """
    Crea un backup comprimido del perfil seleccionado.
    on_progress recibe (porcentaje_aproximado, archivo_actual)
    """
    try:
        files_to_backup, total_files = _collect_files(profile_path, selected_folders, exclusions)

        # Preparar metadatos
        info = {
            "username": username or profile_path.name,
            "domain": domain or "",
            "source_path": str(profile_path),
            "timestamp": datetime.datetime.now().isoformat(),
        }
        total_files += 1  # ProfileInfo.json

        temp_reg = None
        if include_registry:
            temp_reg = Path(tempfile.gettempdir()) / "hkcu_export.reg"
            if export_registry_hkcu(temp_reg, on_log):
                total_files += 1
            else:
                temp_reg = None

        has_ntuser = False
        if ntuser_dat_path and ntuser_dat_path.exists():
            has_ntuser = True
            total_files += 1

        if total_files == 0:
            on_log("No hay archivos para respaldar después de aplicar exclusiones.")
            return False

        processed = 0

        def tick(arcname: str):
            nonlocal processed
            processed += 1
            pct = int((processed / total_files) * 100)
            on_progress(pct, arcname)

        def check_cancel() -> bool:
            if cancel_check and cancel_check():
                on_log("Operación cancelada por el usuario.")
                return True
            return False

        if check_cancel():
            return False

        if format_type == "zip":
            comp = zipfile.ZIP_DEFLATED if compression_level > 0 else zipfile.ZIP_STORED
            zip_ctx = None
            if password:
                if pyzipper is None:
                    on_log("No se puede cifrar el ZIP: pyzipper no está instalado. Instálalo con: pip install pyzipper")
                    return False
                zip_ctx = pyzipper.AESZipFile(
                    output_file, "w",
                    compression=comp,
                    compresslevel=compression_level,
                    encryption=pyzipper.WZ_AES,
                )
                zip_ctx.setpassword(password.encode("utf-8"))
                on_log("ZIP protegido con contraseña (AES-256).")
            else:
                zip_ctx = zipfile.ZipFile(output_file, "w", compression=comp, compresslevel=compression_level)

            with zip_ctx as zf:
                _add_profile_info_to_zip(zf, info)
                tick("ProfileInfo.json")
                for file_path, rel_path in files_to_backup:
                    if check_cancel():
                        return False
                    try:
                        zf.write(file_path, f"Profile/{rel_path}")
                        tick(rel_path)
                    except PermissionError:
                        on_log(f"Permiso denegado (omitido): {rel_path}")
                    except Exception as e:
                        on_log(f"Error con {rel_path}: {e}")
                if has_ntuser:
                    if check_cancel():
                        return False
                    try:
                        zf.write(ntuser_dat_path, "Registry/NTUSER.DAT")
                        tick("Registry/NTUSER.DAT")
                    except Exception as e:
                        on_log(f"Error añadiendo NTUSER.DAT: {e}")
                if temp_reg and temp_reg.exists():
                    if check_cancel():
                        return False
                    try:
                        zf.write(temp_reg, "Registry/HKCU.reg")
                        tick("Registry/HKCU.reg")
                    except Exception as e:
                        on_log(f"Error añadiendo registro: {e}")

        elif format_type == "tar.gz":
            with tarfile.open(output_file, "w:gz") as tf:
                _add_profile_info_to_tar(tf, info)
                tick("ProfileInfo.json")
                for file_path, rel_path in files_to_backup:
                    if check_cancel():
                        return False
                    try:
                        tf.add(file_path, f"Profile/{rel_path}")
                        tick(rel_path)
                    except PermissionError:
                        on_log(f"Permiso denegado (omitido): {rel_path}")
                    except Exception as e:
                        on_log(f"Error con {rel_path}: {e}")
                if has_ntuser:
                    if check_cancel():
                        return False
                    try:
                        tf.add(ntuser_dat_path, "Registry/NTUSER.DAT")
                        tick("Registry/NTUSER.DAT")
                    except Exception as e:
                        on_log(f"Error añadiendo NTUSER.DAT: {e}")
                if temp_reg and temp_reg.exists():
                    if check_cancel():
                        return False
                    try:
                        tf.add(temp_reg, "Registry/HKCU.reg")
                        tick("Registry/HKCU.reg")
                    except Exception as e:
                        on_log(f"Error añadiendo registro: {e}")
        else:
            on_log(f"Formato no soportado: {format_type}")
            return False

        if temp_reg and temp_reg.exists():
            try:
                temp_reg.unlink(missing_ok=True)
            except Exception:
                pass

        on_log("Backup completado exitosamente.")
        return True

    except Exception as e:
        on_log(f"Error general durante backup: {e}")
        return False


def _add_profiles_info_to_zip(zf: zipfile.ZipFile, info: dict):
    data = json.dumps(info, indent=2, ensure_ascii=False).encode("utf-8")
    zf.writestr("ProfilesInfo.json", data)


def _add_profiles_info_to_tar(tf: tarfile.TarFile, info: dict):
    data = json.dumps(info, indent=2, ensure_ascii=False).encode("utf-8")
    ti = tarfile.TarInfo(name="ProfilesInfo.json")
    ti.size = len(data)
    ti.mtime = datetime.datetime.now().timestamp()
    tf.addfile(ti, io.BytesIO(data))


def backup_multiple_profiles(
    profiles: List[tuple],
    selected_folders: List[str],
    output_file: Path,
    format_type: str,
    compression_level: int,
    exclusions: List[str],
    on_progress: Callable[[int, str], None],
    on_log: Callable[[str], None],
    password: Optional[str] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> bool:
    """
    Crea un backup comprimido de múltiples perfiles.
    profiles: lista de tuplas (profile_path, username, domain)
    """
    try:
        all_profiles_info = []
        all_files = []  # [(file_path, arcname), ...]
        total_files = 1  # ProfilesInfo.json

        for profile_path, username, domain in profiles:
            profile_info = {
                "username": username or profile_path.name,
                "domain": domain or "",
                "source_path": str(profile_path),
            }
            all_profiles_info.append(profile_info)

            files_to_backup, count = _collect_files(profile_path, selected_folders, exclusions)
            total_files += count

            for file_path, rel_path in files_to_backup:
                arcname = f"Profiles/{username}/{rel_path}"
                all_files.append((file_path, arcname))

            # Intentar incluir NTUSER.DAT si existe
            ntuser = profile_path / "NTUSER.DAT"
            if ntuser.exists():
                total_files += 1
                all_files.append((ntuser, f"Registry/{username}/NTUSER.DAT"))

        if total_files == 0:
            on_log("No hay archivos para respaldar después de aplicar exclusiones.")
            return False

        info = {
            "profiles": all_profiles_info,
            "timestamp": datetime.datetime.now().isoformat(),
        }

        processed = 0

        def tick(arcname: str):
            nonlocal processed
            processed += 1
            pct = int((processed / total_files) * 100)
            on_progress(pct, arcname)

        def check_cancel() -> bool:
            if cancel_check and cancel_check():
                on_log("Operación cancelada por el usuario.")
                return True
            return False

        if check_cancel():
            return False

        if format_type == "zip":
            comp = zipfile.ZIP_DEFLATED if compression_level > 0 else zipfile.ZIP_STORED
            zip_ctx = None
            if password:
                if pyzipper is None:
                    on_log("No se puede cifrar el ZIP: pyzipper no está instalado. Instálalo con: pip install pyzipper")
                    return False
                zip_ctx = pyzipper.AESZipFile(
                    output_file, "w",
                    compression=comp,
                    compresslevel=compression_level,
                    encryption=pyzipper.WZ_AES,
                )
                zip_ctx.setpassword(password.encode("utf-8"))
                on_log("ZIP protegido con contraseña (AES-256).")
            else:
                zip_ctx = zipfile.ZipFile(output_file, "w", compression=comp, compresslevel=compression_level)

            with zip_ctx as zf:
                _add_profiles_info_to_zip(zf, info)
                tick("ProfilesInfo.json")
                for file_path, arcname in all_files:
                    if check_cancel():
                        return False
                    try:
                        zf.write(file_path, arcname)
                        tick(arcname)
                    except PermissionError:
                        on_log(f"Permiso denegado (omitido): {arcname}")
                    except Exception as e:
                        on_log(f"Error con {arcname}: {e}")

        elif format_type == "tar.gz":
            with tarfile.open(output_file, "w:gz") as tf:
                _add_profiles_info_to_tar(tf, info)
                tick("ProfilesInfo.json")
                for file_path, arcname in all_files:
                    if check_cancel():
                        return False
                    try:
                        tf.add(file_path, arcname)
                        tick(arcname)
                    except PermissionError:
                        on_log(f"Permiso denegado (omitido): {arcname}")
                    except Exception as e:
                        on_log(f"Error con {arcname}: {e}")
        else:
            on_log(f"Formato no soportado: {format_type}")
            return False

        on_log("Backup múltiple completado exitosamente.")
        return True

    except Exception as e:
        on_log(f"Error general durante backup múltiple: {e}")
        return False


def backup_contains_ntuser(backup_file: Path, format_type: str) -> bool:
    """Verifica si el backup contiene un hive NTUSER.DAT."""
    try:
        if format_type == "zip":
            with zipfile.ZipFile(backup_file, "r") as zf:
                return "Registry/NTUSER.DAT" in zf.namelist()
        elif format_type == "tar.gz":
            with tarfile.open(backup_file, "r:gz") as tf:
                return any(m.name == "Registry/NTUSER.DAT" for m in tf.getmembers())
    except Exception:
        pass
    return False


def prepare_domain_profile(
    target_profile_path: Path,
    username: str,
    domain: str,
    on_log: Optional[Callable] = None,
) -> bool:
    """
    Prepara un perfil restaurado para un usuario de dominio asignando
    permisos NTFS y añadiendo el usuario al grupo local.
    Requiere privilegios de administrador.
    """
    if not domain or not username:
        if on_log:
            on_log("No se especificó dominio/usuario; omitiendo preparación de perfil de dominio.")
        return False

    domain_user = f"{domain}\\{username}"
    ok = True

    try:
        # 1. Dar control total al usuario de dominio sobre la carpeta del perfil
        cmd_icacls = [
            "icacls",
            str(target_profile_path),
            "/grant",
            f"{domain_user}:(OI)(CI)F",
            "/T",
            "/C",
        ]
        if on_log:
            on_log(f"Asignando permisos a {domain_user} sobre {target_profile_path}...")
        result = subprocess.run(cmd_icacls, capture_output=True, text=True)
        if result.returncode != 0:
            if on_log:
                on_log(f"icacls falló: {result.stderr.strip()}")
            ok = False
        else:
            if on_log:
                on_log("Permisos asignados correctamente.")

        # 2. Añadir usuario al grupo local de Usuarios
        cmd_net = ["net", "localgroup", "Usuarios", domain_user, "/add"]
        if on_log:
            on_log(f"Añadiendo {domain_user} al grupo local Usuarios...")
        result2 = subprocess.run(cmd_net, capture_output=True, text=True)
        if result2.returncode != 0:
            # El usuario puede ya existir en el grupo; no es fatal
            err = result2.stderr.strip()
            if "1378" in err or "ya es" in err.lower() or "already" in err.lower():
                if on_log:
                    on_log("El usuario ya pertenece al grupo local Usuarios.")
            else:
                if on_log:
                    on_log(f"No se pudo añadir al grupo local: {err}")
                ok = False
        else:
            if on_log:
                on_log("Usuario añadido al grupo local Usuarios.")

        # 3. Intentar tomar posesión (takeown) para evitar problemas de SID anterior
        cmd_takeown = [
            "takeown",
            "/F",
            str(target_profile_path),
            "/R",
            "/D",
            "Y",
        ]
        if on_log:
            on_log("Ajustando propietario del perfil...")
        result3 = subprocess.run(cmd_takeown, capture_output=True, text=True)
        if result3.returncode != 0:
            if on_log:
                on_log(f"takeown advirtió: {result3.stderr.strip()}")
            # No marcamos como fallo; takeown es opcional
        else:
            if on_log:
                on_log("Propietario ajustado correctamente.")

        if on_log:
            if ok:
                on_log(f"Perfil preparado para el dominio {domain}.")
            else:
                on_log("Preparación de dominio finalizada con advertencias.")
        return ok

    except Exception as e:
        if on_log:
            on_log(f"Error preparando perfil de dominio: {e}")
        return False


def read_profile_info(backup_file: Path, format_type: str) -> Optional[dict]:
    """Lee ProfileInfo.json de un backup si existe."""
    try:
        if format_type == "zip":
            with zipfile.ZipFile(backup_file, "r") as zf:
                if "ProfileInfo.json" in zf.namelist():
                    data = zf.read("ProfileInfo.json").decode("utf-8")
                    return json.loads(data)
        elif format_type == "tar.gz":
            with tarfile.open(backup_file, "r:gz") as tf:
                for m in tf.getmembers():
                    if m.name == "ProfileInfo.json":
                        fobj = tf.extractfile(m)
                        if fobj:
                            data = fobj.read().decode("utf-8")
                            return json.loads(data)
    except Exception:
        pass
    return None


def is_zip_encrypted(backup_file: Path) -> bool:
    """Detecta si un archivo ZIP está encriptado revisando los flags de los miembros."""
    try:
        with zipfile.ZipFile(backup_file, "r") as zf:
            for info in zf.infolist():
                if info.flag_bits & 0x1:
                    return True
    except Exception:
        pass
    return False


def restore_profile(
    backup_file: Path,
    target_profile_path: Path,
    format_type: str,
    on_progress: Callable[[int, str], None],
    on_log: Callable[[str], None],
    replace_ntuser: bool = False,
    cancel_check: Optional[Callable[[], bool]] = None,
    password: Optional[str] = None,
) -> bool:
    """Restaura un backup sobre un perfil destino."""
    def check_cancel() -> bool:
        if cancel_check and cancel_check():
            on_log("Operación cancelada por el usuario.")
            return True
        return False

    try:
        if format_type == "zip":
            if password:
                if pyzipper is None:
                    on_log("No se puede desencriptar el ZIP: pyzipper no está instalado.")
                    return False
                zf = pyzipper.AESZipFile(backup_file, "r")
                zf.setpassword(password.encode("utf-8"))
            else:
                zf = zipfile.ZipFile(backup_file, "r")
            with zf:
                namelist = zf.namelist()
                total = len(namelist)
                for i, name in enumerate(namelist):
                    if check_cancel():
                        return False
                    if name == "ProfileInfo.json":
                        continue
                    if name.startswith("Profile/"):
                        dest_name = name[len("Profile/"):]
                        dest_path = target_profile_path / dest_name
                        dest_path.parent.mkdir(parents=True, exist_ok=True)
                        try:
                            with zf.open(name) as src, open(dest_path, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                        except Exception as e:
                            on_log(f"Error extrayendo {name}: {e}")
                    elif name.startswith("Registry/"):
                        dest_path = target_profile_path / name
                        dest_path.parent.mkdir(parents=True, exist_ok=True)
                        try:
                            with zf.open(name) as src, open(dest_path, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                        except Exception as e:
                            on_log(f"Error extrayendo {name}: {e}")
                    pct = int(((i + 1) / total) * 100)
                    on_progress(pct, name)

        elif format_type == "tar.gz":
            with tarfile.open(backup_file, "r:gz") as tf:
                members = tf.getmembers()
                total = len(members)
                for i, member in enumerate(members):
                    if check_cancel():
                        return False
                    if member.name == "ProfileInfo.json":
                        continue
                    if member.name.startswith("Profile/"):
                        dest_name = member.name[len("Profile/"):]
                        final_path = target_profile_path / dest_name
                        final_path.parent.mkdir(parents=True, exist_ok=True)
                        if member.isfile():
                            try:
                                fobj = tf.extractfile(member)
                                if fobj:
                                    with open(final_path, "wb") as dst:
                                        shutil.copyfileobj(fobj, dst)
                            except Exception as e:
                                on_log(f"Error extrayendo {member.name}: {e}")
                    elif member.name.startswith("Registry/"):
                        final_path = target_profile_path / member.name
                        final_path.parent.mkdir(parents=True, exist_ok=True)
                        if member.isfile():
                            try:
                                fobj = tf.extractfile(member)
                                if fobj:
                                    with open(final_path, "wb") as dst:
                                        shutil.copyfileobj(fobj, dst)
                            except Exception as e:
                                on_log(f"Error extrayendo {member.name}: {e}")
                    pct = int(((i + 1) / total) * 100)
                    on_progress(pct, member.name)
        else:
            on_log("Formato no soportado.")
            return False

        if replace_ntuser:
            extracted_ntuser = target_profile_path / "Registry" / "NTUSER.DAT"
            target_ntuser = target_profile_path / "NTUSER.DAT"
            if extracted_ntuser.exists():
                try:
                    shutil.copy2(str(extracted_ntuser), str(target_ntuser))
                    on_log("NTUSER.DAT reemplazado en el perfil destino.")
                except PermissionError:
                    on_log(
                        "No se pudo reemplazar NTUSER.DAT: el archivo está bloqueado. "
                        "Asegúrate de que el usuario destino no tenga sesión iniciada, o copia "
                        f"manualmente '{extracted_ntuser}' a '{target_ntuser}'."
                    )
                except Exception as e:
                    on_log(f"Error reemplazando NTUSER.DAT: {e}")
            else:
                on_log("No se encontró Registry/NTUSER.DAT en el backup; omitiendo reemplazo.")

        on_log("Restore completado.")
        return True
    except Exception as e:
        on_log(f"Error durante restore: {e}")
        return False
