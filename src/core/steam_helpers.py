import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import psutil

import vdf

logger = logging.getLogger(__name__)

_sharedconfig_suffix = os.path.join("7", "remote", "sharedconfig.vdf")

MILLENNIUM_UNINSTALL_URL = (
    "https://docs.steambrew.app/users/parting-ways/uninstall"
)
MILLENNIUM_UNINSTALL_COMMAND = (
    "sudo rm -rf /usr/lib/millennium /usr/share/millennium "
    '"${XDG_CONFIG_HOME:-$HOME/.config}/millennium" '
    '"${XDG_DATA_HOME:-$HOME/.local/share}/millennium"\n'
    "sudo mv /usr/bin/steam.millennium.bak /usr/bin/steam"
)
MILLENNIUM_UNINSTALL_COMMAND_FISH = (
    "sudo rm -rf /usr/lib/millennium /usr/share/millennium\n"
    "sudo mv /usr/bin/steam.millennium.bak /usr/bin/steam"
)


def find_millennium_installation():
    """Return Millennium leftovers that can prevent Steam from opening on Linux."""
    if sys.platform != "linux":
        return []
    config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    candidates = [
        "/usr/lib/millennium",
        "/usr/share/millennium",
        os.path.join(config_home, "millennium"),
        os.path.join(data_home, "millennium"),
        "/usr/bin/steam.millennium.bak",
    ]
    return [path for path in candidates if os.path.exists(path)]


def _atomic_write_text(path, content: str) -> None:
    """Write text through a temp file in the same directory and replace the target."""
    target_dir = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(dir=target_dir, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def disable_steam_cloud(steam_path, appid):
    userdata = os.path.join(steam_path, "userdata")
    if not os.path.isdir(userdata):
        return 0
    changed = 0
    for user in os.listdir(userdata):
        cfg = os.path.join(userdata, user, _sharedconfig_suffix)
        if not os.path.isfile(cfg):
            continue
        try:
            with open(cfg, encoding="utf-8", errors="ignore") as f:
                data = vdf.parse(f)
            steam = (
                data.setdefault("UserRoamingConfigStore", {})
                .setdefault("Software", {})
                .setdefault("Valve", {})
                .setdefault("Steam", {})
            )
            entry = steam.setdefault("apps", {}).setdefault(str(appid), {})
            if entry.get("cloudenabled") == "0":
                continue
            entry["cloudenabled"] = "0"
            backup = cfg + ".bak"
            if not os.path.exists(backup):
                shutil.copy2(cfg, backup)
            _atomic_write_text(cfg, vdf.dumps(data, pretty=True))
            changed += 1
        except (OSError, ValueError) as e:
            logger.error(f"Failed to disable Steam Cloud for {appid}: {e}")
    return changed


_slssteam_so_path_cache = None
_library_inject_so_path_cache = None


def find_steam_install():
    if sys.platform == "win32":
        return _find_steam_windows()
    elif sys.platform == "linux":
        return _find_steam_linux()
    else:
        logger.warning(
            f"Automatic Steam path detection is not supported on this OS: {sys.platform}."
        )
        return None


def _find_steam_windows():
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
        winreg.CloseKey(key)
        logger.info(f"Found Steam installation at: {steam_path}")
        return os.path.normpath(steam_path)
    except OSError:
        logger.error("Failed to read Steam path from registry.")
        return None


def _find_steam_linux():
    home_dir = os.path.expanduser("~")
    potential_paths = [
        os.path.join(home_dir, ".steam", "steam"),
        os.path.join(home_dir, ".local", "share", "Steam"),
        os.path.join(
            home_dir, ".var", "app", "com.valvesoftware.Steam", "data", "Steam"
        ),
    ]

    for path in potential_paths:
        if os.path.isdir(os.path.join(path, "steamapps")):
            real_path = os.path.realpath(path)
            logger.info(f"Found Steam installation at: {real_path} (from {path})")
            return real_path

    logger.error("Could not find Steam installation in common Linux directories.")
    return None


def parse_library_folders(vdf_path):
    library_paths = []
    try:
        with open(vdf_path, "r", encoding="utf-8") as f:
            content = f.read()
        matches = re.findall(r"^\s*\"(?:path|\d+)\"\s*\"(.*?)\"", content, re.MULTILINE)
        for path in matches:
            normalized_path = path.replace("\\\\", "\\")
            if os.path.isdir(os.path.join(normalized_path, "steamapps")):
                library_paths.append(normalized_path)
    except OSError as e:
        logger.error(f"Failed to parse libraryfolders.vdf: {e}")
    return library_paths


def get_steam_libraries():
    steam_path = find_steam_install()
    if not steam_path:
        return []

    all_libraries = {os.path.realpath(steam_path)}
    vdf_path = os.path.join(steam_path, "steamapps", "libraryfolders.vdf")

    if os.path.exists(vdf_path):
        additional_libraries = parse_library_folders(vdf_path)
        for lib_path in additional_libraries:
            all_libraries.add(os.path.realpath(lib_path))

    return list(all_libraries)


def get_default_steam_library():
    """Main Steam library (install root) — default destination for new games."""
    steam_path = find_steam_install()
    if steam_path and os.path.isdir(os.path.join(steam_path, "steamapps")):
        return os.path.realpath(steam_path)
    libraries = get_steam_libraries()
    return libraries[0] if libraries else None


def kill_steam_process():
    global _slssteam_so_path_cache, _library_inject_so_path_cache
    _slssteam_so_path_cache = None
    _library_inject_so_path_cache = None

    process_name = "steam.exe" if sys.platform == "win32" else "steam"
    steam_proc = next(
        (
            p
            for p in psutil.process_iter(["pid", "name"])
            if (p.info.get("name") or "").lower() == process_name
        ),
        None,
    )

    if not steam_proc:
        logger.warning(f"{process_name} process not found.")
        return False

    if sys.platform == "linux":
        pid = steam_proc.pid
        maps_file = f"/proc/{pid}/maps"
        try:
            with open(maps_file, "r") as f:
                for line in f:
                    if "SLSsteam.so" in line:
                        parts = line.split()
                        if len(parts) > 5 and os.path.exists(parts[-1]):
                            _slssteam_so_path_cache = parts[-1]
                            logger.info(
                                f"Found and cached SLSsteam.so path: {_slssteam_so_path_cache}"
                            )
                    elif (
                        "library-inject.so" in line
                        or "libSLS-library-inject.so" in line
                    ):
                        parts = line.split()
                        if len(parts) > 5 and os.path.exists(parts[-1]):
                            _library_inject_so_path_cache = parts[-1]
                            logger.info(
                                f"Found and cached library-inject.so path: {_library_inject_so_path_cache}"
                            )
        except OSError as e:
            logger.error(f"Error reading process maps for library paths: {e}")

    try:
        steam_proc.kill()
        steam_proc.wait(timeout=5)
        logger.info(f"Successfully terminated {process_name} (PID: {steam_proc.pid}).")
        return True
    except psutil.Error as e:
        logger.error(f"Failed to terminate {process_name}: {e}")
        return False


def start_steam():
    """Start Steam on Windows, or attempt to start Steam with SLSsteam integration on Linux
    Returns: "SUCCESS", "FAILED", or "NEEDS_USER_PATH"
    """
    global _slssteam_so_path_cache, _library_inject_so_path_cache
    logger.info("Attempting to start Steam...")

    try:
        if sys.platform == "win32":
            steam_path = find_steam_install()
            if not steam_path:
                return "FAILED"
            exe_path = os.path.join(steam_path, "steam.exe")
            if not os.path.exists(exe_path):
                return "FAILED"
            from utils.yaml_config_manager import is_greenluma_wrapper_mode_enabled

            if is_greenluma_wrapper_mode_enabled() and run_dll_injector(steam_path):
                logger.info("Started Steam through GreenLuma injector.")
                return "SUCCESS"
            subprocess.Popen([exe_path])
            return "SUCCESS"

        elif sys.platform == "linux":
            slssteam_path = _slssteam_so_path_cache
            library_inject_path = _library_inject_so_path_cache

            if not slssteam_path:
                default_slssteam_paths = [
                    "/usr/lib32/libSLSsteam.so",
                    os.path.expanduser("~/.local/share/SLSsteam/SLSsteam.so"),
                    os.path.expanduser(
                        "~/.var/app/com.valvesoftware.Steam/.local/share/SLSsteam/SLSsteam.so"
                    ),
                ]
                for path in default_slssteam_paths:
                    if os.path.exists(path):
                        slssteam_path = path
                        logger.info(f"Found SLSsteam.so at: {path}")
                        break

            if not library_inject_path:
                default_library_inject_paths = [
                    "/usr/lib32/libSLS-library-inject.so",
                    os.path.expanduser("~/.local/share/SLSsteam/library-inject.so"),
                    os.path.expanduser(
                        "~/.var/app/com.valvesoftware.Steam/.local/share/SLSsteam/library-inject.so"
                    ),
                ]
                for path in default_library_inject_paths:
                    if os.path.exists(path):
                        library_inject_path = path
                        logger.info(f"Found library-inject.so at: {path}")
                        break

            if slssteam_path and library_inject_path:
                if os.path.exists(slssteam_path) and os.path.exists(
                    library_inject_path
                ):
                    success = start_steam_with_slssteam(
                        slssteam_path, library_inject_path
                    )
                    if success == "SUCCESS":
                        _slssteam_so_path_cache = None
                        _library_inject_so_path_cache = None
                    return success
                else:
                    logger.warning("Cached library paths no longer exist")
                    return "NEEDS_USER_PATH"
            else:
                missing = []
                if not slssteam_path:
                    missing.append("SLSsteam.so")
                if not library_inject_path:
                    missing.append("library-inject.so")
                logger.warning(f"Missing libraries: {', '.join(missing)}")
                return "NEEDS_USER_PATH"
        else:
            return "FAILED"
    except (OSError, subprocess.SubprocessError) as e:
        logger.error(f"Failed to execute Steam: {e}", exc_info=True)
        return "FAILED"


def start_steam_with_slssteam(slssteam_path=None, library_inject_path=None):
    """Start Steam on Linux with SLSsteam.so AND library-inject.so via LD_AUDIT
    Returns: "SUCCESS", "FAILED", or "NEEDS_USER_PATH"
    """

    if sys.platform != "linux":
        logger.error("start_steam_with_slssteam is only supported on Linux")
        return "FAILED"

    if not slssteam_path or not os.path.exists(slssteam_path):
        logger.error(f"SLSsteam.so path is invalid or does not exist: {slssteam_path}")
        return "NEEDS_USER_PATH"

    if not library_inject_path or not os.path.exists(library_inject_path):
        logger.error(
            f"library-inject.so path is invalid or does not exist: {library_inject_path}"
        )
        return "NEEDS_USER_PATH"

    try:
        logger.info(
            f"Executing Steam with LD_AUDIT: {library_inject_path}:{slssteam_path}"
        )
        env = os.environ.copy()
        env["LD_AUDIT"] = f"{library_inject_path}:{slssteam_path}"
        subprocess.Popen(["steam"], env=env)
        return "SUCCESS"
    except (OSError, subprocess.SubprocessError) as e:
        logger.error(
            f"Failed to execute steam with provided libraries: {e}", exc_info=True
        )
        return "FAILED"


def get_greenluma_dir():
    """GreenLuma 2026 payload + injector installed by ACCELA."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    path = os.path.join(appdata, "ACCELA", "greenluma")
    return path if os.path.isdir(path) else None


def run_dll_injector(steam_path):
    if sys.platform != "win32":
        return False
    for directory in (get_greenluma_dir(), steam_path):
        if not directory:
            continue
        injector_path = os.path.join(directory, "DLLInjector.exe")
        if os.path.exists(injector_path):
            try:
                subprocess.Popen(
                    [injector_path],
                    cwd=directory,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                return True
            except (OSError, subprocess.SubprocessError):
                return False
    return False


def get_library_index(library_path: str, steam_path: str | None = None) -> int:
    """Get the library index from libraryfolders.vdf for a given library path.

    If `steam_path` is provided, it will be used instead of calling
    `find_steam_install()` (useful to avoid repeated lookups).
    """
    if not steam_path:
        steam_path = find_steam_install()
    if not steam_path:
        return 0

    vdf_path = os.path.join(steam_path, "steamapps", "libraryfolders.vdf")
    if not os.path.exists(vdf_path):
        return 0

    try:
        with open(vdf_path, "r", encoding="utf-8") as f:
            content = f.read()

        lines = content.split("\n")
        current_index = None

        for line in lines:
            index_match = re.match(r'^\s*"(\d+)"\s*$', line)
            if index_match:
                current_index = int(index_match.group(1))
                continue

            path_match = re.match(r'^\s*"path"\s*"([^"]+)"', line)
            if path_match and current_index is not None:
                path = path_match.group(1).replace("\\\\", "\\")
                if os.path.realpath(path) == os.path.realpath(library_path):
                    return current_index

        return 0
    except (OSError, ValueError) as e:
        logger.error(f"Failed to get library index: {e}")
        return 0


def slssteam_api_send(command: str) -> bool:
    """Send a command to SLSsteam API via named pipe."""
    if sys.platform != "linux":
        return False

    pipe_path = "/tmp/SLSsteam.API"

    try:
        with open(pipe_path, "w") as f:
            f.write(command)
            f.flush()
        logger.info(f"SLSsteam API command sent: {command}")
        return True
    except OSError:
        return False


def fix_greenluma_offline_mode():
    """Fix WantsOfflineMode in loginusers.vdf to prevent Steam breakage with GreenLuma.

    When Steam is closed with Offline Mode enabled and then launched with GreenLuma,
    it can break Steam. This function automatically changes WantsOfflineMode from 1 to 0.
    """
    if sys.platform != "win32":
        return

    try:
        from utils.settings import get_settings
        from utils.yaml_config_manager import is_greenluma_wrapper_mode_enabled
    except ImportError:
        return

    settings = get_settings()
    if not is_greenluma_wrapper_mode_enabled():
        return

    if not settings.value("sls_config_management", True, type=bool):
        return

    steam_path = find_steam_install()
    if not steam_path:
        return

    login_file = os.path.join(steam_path, "config", "loginusers.vdf")
    if not os.path.exists(login_file):
        return

    try:
        import vdf

        with open(login_file, "r", encoding="utf-8", errors="ignore") as f:
            data = vdf.load(f)

        fixed = False
        for user in data.get("users", {}).values():
            if user.get("WantsOfflineMode") == "1":
                user["WantsOfflineMode"] = "0"
                fixed = True

        if fixed:
            backup = login_file + ".bak"
            if not os.path.exists(backup):
                shutil.copy2(login_file, backup)
            buf = io.StringIO()
            vdf.dump(data, buf)
            _atomic_write_text(login_file, buf.getvalue())
            logger.info(
                "Fixed WantsOfflineMode in loginusers.vdf to prevent GreenLuma issues"
            )
    except ImportError:
        logger.warning("vdf library not installed, cannot fix offline mode")
    except OSError as e:
        logger.error(f"Failed to fix offline mode: {e}")


def find_next_applist_number(app_list_dir):
    """Find the next available AppList number"""
    if not os.path.exists(app_list_dir):
        os.makedirs(app_list_dir)
        return 1

    max_num = 0
    try:
        for filename in os.listdir(app_list_dir):
            match = re.match(r"^(\d+)\.txt$", filename)
            if match:
                num = int(match.group(1))
                if num > max_num:
                    max_num = num
    except OSError as e:
        logger.error(f"Error scanning AppList directory: {e}")

    return max_num + 1


def app_id_exists_in_applist(app_list_dir, app_id_to_check):
    """Check if AppID already exists in AppList"""
    if not os.path.exists(app_list_dir):
        return False

    try:
        for filename in os.listdir(app_list_dir):
            if filename.lower().endswith(".txt"):
                filepath = os.path.join(app_list_dir, filename)
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        content = f.read().strip()
                        if content == app_id_to_check:
                            return True
                except (OSError, UnicodeDecodeError):
                    continue
    except OSError:
        pass

    return False


def write_greenluma_applist_ini(app_list_dir, game_appid):
    """GreenLuma 2026 maps an owned app (donor) to the game to unlock.

    GreenLuma only honours donor keys the account owns; 7 (Steam client),
    480 (Spacewar) and 90 are granted to every account. One donor licenses
    one game, so never reassign a donor already mapped to another app.
    """
    ini_path = os.path.join(app_list_dir, "AppList.ini")
    donors = ["480", "90", "7"]
    target = str(game_appid)
    try:
        lines = []
        if os.path.exists(ini_path):
            with open(ini_path, encoding="utf-8") as f:
                lines = [
                    ln.strip()
                    for ln in f.read().splitlines()
                    if ln.strip() and not ln.strip().startswith("[")
                ]
        if any(ln.split("=")[-1].strip() == target for ln in lines):
            return
        used = {ln.split("=")[0].strip() for ln in lines if "=" in ln}
        donor = next((d for d in donors if d not in used), None)
        if donor is None:
            # Only 3 auto-owned donors exist; a 4th game waits until uninstall
            # frees one slot.
            logger.warning(
                f"No free GreenLuma donor for AppID {target}; "
                "existing games keep their license"
            )
            return
        lines.append(f"{donor} = {target}")
        _atomic_write_text(ini_path, "[AppList]\n" + "\n".join(lines) + "\n")
        logger.info(f"Updated GreenLuma AppList.ini: {donor} -> {target}")
    except OSError as e:
        logger.error(f"Failed to write GreenLuma AppList.ini: {e}")


def remove_greenluma_applist_mapping(steam_path, appid):
    """Remove AppList.ini donor mappings for appid from Steam and ACCELA dirs."""
    target = str(appid)
    candidates = []
    if steam_path:
        candidates.append(os.path.join(steam_path, "AppList", "AppList.ini"))
    greenluma_dir = get_greenluma_dir()
    if greenluma_dir:
        candidates.append(os.path.join(greenluma_dir, "AppList", "AppList.ini"))

    removed = 0
    for ini_path in dict.fromkeys(candidates):
        if not os.path.exists(ini_path):
            continue
        try:
            with open(ini_path, encoding="utf-8") as f:
                lines = f.read().splitlines()
            kept = []
            for line in lines:
                stripped = line.strip()
                if (
                    stripped
                    and not stripped.startswith("[")
                    and "=" in stripped
                    and stripped.split("=", 1)[1].strip() == target
                ):
                    removed += 1
                    continue
                kept.append(line)
            if len(kept) != len(lines):
                _atomic_write_text(
                    ini_path, "\n".join(kept) + ("\n" if kept else "")
                )
                logger.info(
                    f"Removed GreenLuma AppList.ini mapping for AppID {target} from {ini_path}"
                )
        except OSError as e:
            logger.error(f"Failed to clean GreenLuma AppList.ini {ini_path}: {e}")
    return removed
