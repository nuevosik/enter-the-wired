import logging
import os
import re
import zipfile
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from core.steam_helpers import (
    get_steam_libraries,
    get_library_index,
    find_steam_install,
)
from core.tasks.manifest_check_task import ManifestCheckTask
from utils.helpers import get_base_path
from utils.task_runner import TaskRunner
from utils.yaml_config_manager import (
    get_user_config_path,
    add_additional_app,
    remove_additional_app,
    fix_slssteam_config_indentation,
    get_app_tokens,
    add_app_token,
    is_greenluma_wrapper_mode_enabled,
    is_slssteam_mode_enabled,
)
from utils.wrapper_metadata import load_selected_dlcs, persist_selected_dlcs

logger = logging.getLogger(__name__)

UPDATE_STATUS = {
    "UPDATE_AVAILABLE": "update_available",
    "UP_TO_DATE": "up_to_date",
    "CANNOT_DETERMINE": "cannot_determine",
    "CHECKING": "checking",
}


class GameManager(QObject):
    """
    Manager for handling game library operations.
    Manages game metadata, library view, and game-related operations.
    """

    game_updated = pyqtSignal(str)
    library_updated = pyqtSignal()
    game_selected = pyqtSignal(str)
    scan_complete = pyqtSignal(int)
    game_update_status_changed = pyqtSignal(str, str)

    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.settings = main_window.settings

        self.games = []
        self.selected_game = None
        self.filtered_games = []

        self.manifest_check_task = None
        self.manifest_check_runner = None
        self._games_to_check = []

        self.scan_runner = None
        self._scan_cancelled = False

        logger.info("GameManager initialized")

    @staticmethod
    def _get_sorted_games(games_list):
        """Helper method to sort games by name (case-insensitive)"""
        return sorted(games_list, key=lambda x: x.get("game_name", "").lower())

    def add_game(self, game_data):
        """Add a game to the library"""
        # TODO: Implement game addition logic
        logger.info(f"Adding game to library: {game_data.get('game_name', 'Unknown')}")
        self.games.append(game_data)
        self.games = self._get_sorted_games(self.games)
        self._apply_filters()
        self.library_updated.emit()

    def remove_game(self, game_id):
        """Remove a game from the library"""
        # TODO: Implement game removal logic
        logger.info(f"Removing game from library: {game_id}")
        self.games = [g for g in self.games if g.get("appid") != game_id]
        self.games = self._get_sorted_games(self.games)
        self._apply_filters()
        self.library_updated.emit()

    def get_game(self, game_id):
        """Get a specific game by ID"""
        for game in self.games:
            if game.get("appid") == game_id:
                return game
        return None

    def get_all_games(self):
        """Get all games in the library - returns sorted list"""
        games_to_return = self.filtered_games if self.filtered_games else self.games
        return self._get_sorted_games(games_to_return)

    def select_game(self, game_id):
        """Select a specific game"""
        game = self.get_game(game_id)
        if game:
            self.selected_game = game
            self.game_selected.emit(game_id)
            logger.info(
                f"Selected game: {game.get('game_name', 'Unknown')} ({game_id})"
            )
            return True
        return False

    def update_game(self, game_id, game_data):
        """Update game information"""
        # TODO: Implement game update logic
        logger.info(f"Updating game: {game_id}")
        for i, game in enumerate(self.games):
            if game.get("appid") == game_id:
                self.games[i].update(game_data)
                self.games = self._get_sorted_games(self.games)
                self.game_updated.emit(game_id)
                self._apply_filters()
                self.library_updated.emit()
                return True
        return False

    def _apply_filters(self):
        """Apply current filters to the game list"""
        # TODO: Implement filtering logic
        self.filtered_games = self._get_sorted_games(self.games)

    def search_games(self, query):
        """Search games by name or other criteria"""
        # TODO: Implement search functionality
        if not query:
            self.filtered_games = []
            self._apply_filters()
            self.library_updated.emit()
            return

        query = query.lower()
        matched_games = [
            game for game in self.games if query in game.get("game_name", "").lower()
        ]
        self.filtered_games = self._get_sorted_games(matched_games)
        self.library_updated.emit()

    def clear_filters(self):
        """Clear all applied filters"""
        self.filtered_games = []
        self._apply_filters()
        self.library_updated.emit()

    def check_game_updates_async(self):
        """
        Start async update checking for all games in the library.
        Games appear with 'checking' status initially, then update individually.
        """
        if (
            self.manifest_check_task is not None
            or self.manifest_check_runner is not None
        ):
            logger.info("Cancelling previous manifest check task")
            self.cancel_update_checks()

        self._games_to_check = [
            g for g in self.games if g.get("appid") not in ("0", "N/A", "unknown")
        ]

        if not self._games_to_check:
            logger.info("No games with valid appids to check")
            return

        logger.info(
            f"Starting async update check for {len(self._games_to_check)} games"
        )

        self.manifest_check_task = ManifestCheckTask(self._games_to_check)

        self.manifest_check_task.game_update_checked.connect(
            self._on_game_update_checked
        )
        self.manifest_check_task.progress.connect(self._on_update_check_progress)
        self.manifest_check_task.completed.connect(self._on_update_check_completed)
        self.manifest_check_task.error.connect(self._on_update_check_error)

        self.manifest_check_runner = TaskRunner()
        self.manifest_check_runner.cleanup_complete.connect(
            self._on_manifest_check_runner_cleanup
        )
        self.manifest_check_runner.run(self.manifest_check_task.run)

    def _on_game_update_checked(self, appid, update_status):
        """Handle individual game update check result"""
        for game in self.games:
            if game.get("appid") == appid:
                game["update_status"] = update_status
                logger.debug(f"Updated status for game {appid}: {update_status}")
                self.game_update_status_changed.emit(appid, update_status)
                break

    @staticmethod
    def _on_update_check_progress(current, total):
        """Handle update check progress"""
        logger.debug(f"Update check progress: {current}/{total}")

    @staticmethod
    def _on_update_check_completed():
        """Handle update check completion"""
        logger.info("All game updates checked")

    @staticmethod
    def _on_update_check_error(error_info):
        """Handle update check error"""
        exc_type, exc_msg, exc_traceback = error_info
        logger.error(
            f"Error during update check: {exc_msg}",
            exc_info=(exc_type, exc_msg, exc_traceback),
        )

    def _on_manifest_check_runner_cleanup(self):
        """Handle TaskRunner cleanup completion - called when thread finishes"""
        logger.debug("TaskRunner cleanup complete, clearing references")
        self.manifest_check_task = None
        self.manifest_check_runner = None
        self._games_to_check = []

    def scan_steam_libraries_async(self):
        """
        Start an async scan of Steam library directories for installed Steam games.
        The UI will update automatically when the scan completes via signals.
        """
        logger.info("Starting async scan of Steam libraries for installed Steam games...")

        self._scan_cancelled = False

        self.games.clear()
        self.filtered_games.clear()

        def do_scan():
            return self._perform_scan()

        self.scan_runner = TaskRunner()
        self.scan_runner.run(do_scan)

    def cancel_scan(self):
        """Cancel any in-progress library scan."""
        self._scan_cancelled = True
        if self.scan_runner is not None:
            try:
                self.scan_runner.stop(wait_ms=0, terminate_on_timeout=False)
            except Exception as e:
                logger.debug(f"Error stopping scan runner: {e}")
            self.scan_runner = None

    def _perform_scan(self):
        """
        Internal method that performs the actual scan.
        Returns the number of games found.
        """
        steam_libraries = get_steam_libraries()

        if not steam_libraries:
            logger.warning("No Steam libraries found")
            return 0

        logger.info(f"Found {len(steam_libraries)} Steam library location(s)")

        games_found = 0
        scanned_libraries = 0

        steam_install_path = find_steam_install()

        for library_path in steam_libraries:
            if self._scan_cancelled:
                logger.info("Scan cancelled before scanning remaining libraries")
                break
            logger.info(f"Scanning library: {library_path}")
            scanned_libraries += 1

            games_found += self._scan_library(library_path, steam_install_path)

        accela_games_found = sum(
            1 for game in self.games if game.get("is_accela_install")
        )
        logger.info(
            "Scan complete. Scanned %s library location(s), found %s installed Steam "
            "game(s) (%s ACCELA-managed).",
            scanned_libraries,
            games_found,
            accela_games_found,
        )
        self.games = self._get_sorted_games(self.games)
        self._apply_filters()

        self._fix_slssteam_config()

        self._sync_games_to_slssteam_config()

        self._sync_app_tokens_from_manifests()

        def update_ui():
            self.library_updated.emit()
            self.scan_complete.emit(games_found)

        QTimer.singleShot(0, update_ui)

        if games_found > 0:
            logger.info("Starting async update check for collected games")
            self.check_game_updates_async()

        return games_found

    def _scan_library(self, library_path, steam_install_path):
        """Scan a single Steam library for games."""
        games_found = 0
        steamapps_path = os.path.join(library_path, "steamapps")
        if not os.path.exists(steamapps_path):
            logger.warning(f"Steamapps directory not found at: {steamapps_path}")
            return 0

        common_path = os.path.join(steamapps_path, "common")
        if not os.path.exists(common_path):
            logger.warning(f"Common directory not found at: {common_path}")
            return 0

        seen_paths = {game.get("install_path") for game in self.games}

        try:
            with os.scandir(common_path) as entries:
                for entry in entries:
                    if self._scan_cancelled:
                        logger.info("Scan cancelled during library scan")
                        break
                    try:
                        if not entry.is_dir():
                            continue

                        game_name = entry.name
                        game_path = entry.path

                        if game_path in seen_paths:
                            continue

                        if not self._has_game_content(game_path):
                            logger.debug(f"  Skipped empty game folder: {game_name}")
                            continue

                        marker_path = self._get_accela_marker_path(game_path)
                        game_data = self._collect_game_data(
                            game_path,
                            game_name,
                            library_path,
                            steam_install_path,
                            marker_path=marker_path,
                        )
                        if game_data:
                            self.games.append(game_data)
                            seen_paths.add(game_path)
                            games_found += 1
                            logger.debug(
                                "  Found %s game: %s",
                                "ACCELA" if marker_path else "Steam",
                                game_name,
                            )
                    except (OSError, FileNotFoundError, PermissionError):
                        continue

        except OSError as e:
            logger.error(f"Error scanning {common_path}: {e}")

        return games_found

    @staticmethod
    def _has_game_content(game_path):
        """
        Check if the game folder has actual content beyond ACCELA marker folders.
        Returns True if there are files or folders other than the marker folders.
        """
        try:
            ignore_names = {".accela", ".depotdownloader", "desktop.ini", "thumbs.db"}

            with os.scandir(game_path) as entries:
                for entry in entries:
                    try:
                        name = entry.name
                        lname = name.lower()

                        if lname in ignore_names or name.startswith("."):
                            continue

                        if entry.is_file() or entry.is_dir():
                            return True
                    except (OSError, FileNotFoundError, PermissionError):
                        continue

            return False
        except OSError:
            return False

    @staticmethod
    def _get_accela_marker_path(game_path):
        """Return the ACCELA marker folder path for a game, if present."""
        for marker_name in (".ACCELA", ".DepotDownloader"):
            marker_path = os.path.join(game_path, marker_name)
            if os.path.exists(marker_path):
                return marker_path
        return None

    @staticmethod
    def _fix_slssteam_config():
        """
        Fix indentation of AdditionalApps entries in SLSsteam config.yaml.
        This runs automatically after a scan completes to fix any misformatted
        entries from older versions of ACCELA.
        """
        config_path = get_user_config_path()
        if config_path.exists():
            fix_slssteam_config_indentation(config_path)

    def _sync_games_to_slssteam_config(self):
        """
        Sync found games to SLSsteam AdditionalApps if integration is enabled.
        This runs automatically after a scan completes.
        """
        if not is_slssteam_mode_enabled():
            return

        config_path = get_user_config_path()
        if not config_path.exists():
            logger.debug("SLSsteam config.yaml not found, skipping sync")
            return

        added_count = 0
        for game in self.games:
            if not game.get("is_accela_install"):
                continue
            appid = game.get("appid")
            game_name = game.get("game_name", "")
            if appid and appid not in ("0", "N/A", "unknown"):
                if add_additional_app(config_path, appid, game_name):
                    added_count += 1

        if added_count > 0:
            logger.info(f"Synced {added_count} game(s) to SLSsteam AdditionalApps")

    def _sync_app_tokens_from_manifests(self):
        """
        Check all ZIPs in morrenus_manifests for apptokens
        and add any missing tokens to config.yaml.
        Called after game library scan completes.
        """
        if not is_slssteam_mode_enabled():
            return

        config_path = get_user_config_path()
        if not config_path.exists():
            logger.debug("SLSsteam config.yaml not found, skipping token sync")
            return

        manifests_dir = Path(get_base_path()) / "morrenus_manifests"
        if not manifests_dir.exists():
            logger.debug("morrenus_manifests directory not found")
            return

        existing_tokens = get_app_tokens(config_path)
        logger.debug(f"Found {len(existing_tokens)} existing AppTokens in config")

        zip_pattern = re.compile(r"^accela_fetch_(\d+)\.zip$")

        tokens_added = 0
        tokens_skipped = 0

        try:
            for zip_file in manifests_dir.glob("accela_fetch_*.zip"):
                match = zip_pattern.match(zip_file.name)
                if not match:
                    continue

                app_id = match.group(1)

                if app_id in existing_tokens:
                    tokens_skipped += 1
                    continue

                try:
                    with zipfile.ZipFile(zip_file, "r") as zip_ref:
                        lua_files = [
                            f for f in zip_ref.namelist() if f.endswith(".lua")
                        ]
                        if not lua_files:
                            continue

                        lua_content = zip_ref.read(lua_files[0]).decode("utf-8")

                        token_pattern = r'addtoken\s*\(\s*\d+\s*,\s*"([^"]+)"\s*\)'
                        token_match = re.search(
                            token_pattern, lua_content, re.IGNORECASE
                        )

                        if not token_match:
                            continue

                        app_token = token_match.group(1)

                        if add_app_token(config_path, app_id, app_token):
                            tokens_added += 1
                            logger.info(
                                f"Added missing AppToken for AppID {app_id} from {zip_file.name}"
                            )
                        else:
                            tokens_skipped += 1

                except Exception as e:
                    logger.warning(f"Failed to extract token from {zip_file.name}: {e}")
                    continue

        except Exception as e:
            logger.error(
                f"Error scanning morrenus_manifests for tokens: {e}", exc_info=True
            )
            return

        if tokens_added > 0:
            logger.info(
                f"Synced {tokens_added} missing AppToken(s) from morrenus_manifests"
            )
        if tokens_skipped > 0:
            logger.debug(f"Skipped {tokens_skipped} AppToken(s) that already exist")

    def _collect_game_data(
        self,
        game_path,
        game_name,
        library_path,
        steam_path=None,
        marker_path=None,
    ):
        """
        Collect game data from installation directory.
        Returns a dictionary with game information.
        """
        try:
            if self._scan_cancelled:
                return None

            marker_path = marker_path or self._get_accela_marker_path(game_path)
            is_accela_install = bool(marker_path)

            appmanifest_path, appid = self._parse_acf_for_appid(library_path, game_name)

            if not appid:
                logger.warning(
                    f"FAILED to determine AppID for '{game_name}'. Game will have AppID='0' (unknown). This may happen if the ACF file's installdir doesn't match the folder name exactly."
                )

            install_dir = game_name

            game_data = {
                "appid": appid or "0",
                "game_name": game_name,
                "install_dir": install_dir,
                "install_path": game_path,
                "library_path": library_path,
                "library_index": get_library_index(library_path, steam_path),
                "size_on_disk": 0,
                "source": "ACCELA" if is_accela_install else "Steam",
                "is_accela_install": is_accela_install,
                "depot_downloader_path": marker_path or "",
                "accela_marker_path": marker_path or "",
                "appmanifest_path": appmanifest_path or "",
            }

            if is_accela_install:
                persisted_selected_dlcs = load_selected_dlcs(game_path)
                if persisted_selected_dlcs:
                    game_data["selected_dlcs"] = persisted_selected_dlcs
                    game_data["dlcs"] = {
                        dlc_id: "" for dlc_id in persisted_selected_dlcs
                    }
                elif os.name == "nt" and appid and appid not in ("0", "N/A", "unknown"):
                    inferred_selected_dlcs = (
                        self._infer_selected_dlcs_from_applist_and_manifest(appid)
                    )
                    if inferred_selected_dlcs:
                        game_data["selected_dlcs"] = inferred_selected_dlcs
                        game_data["dlcs"] = {
                            dlc_id: "" for dlc_id in inferred_selected_dlcs
                        }
                        if persist_selected_dlcs(game_path, inferred_selected_dlcs):
                            logger.debug(
                                f"Migrated and persisted {len(inferred_selected_dlcs)} DLC ID(s) for AppID {appid}"
                            )

            size_on_disk = 0
            acf_size_available = False

            if appmanifest_path and os.path.exists(appmanifest_path):
                acf_size_available = self._parse_acf_for_metadata(
                    appmanifest_path, game_data
                )
                if acf_size_available:
                    size_on_disk = game_data["size_on_disk"]

            if not acf_size_available:
                logger.debug(
                    f"ACF SizeOnDisk not available, calculating size manually for {game_name}"
                )
                try:
                    for dirpath, dirnames, filenames in os.walk(game_path):
                        if self._scan_cancelled:
                            return None
                        for filename in filenames:
                            if self._scan_cancelled:
                                return None
                            filepath = os.path.join(dirpath, filename)
                            try:
                                if os.path.isfile(filepath) or os.path.islink(filepath):
                                    size_on_disk += os.lstat(filepath).st_size
                            except (OSError, FileNotFoundError, PermissionError):
                                pass
                except OSError:
                    pass

            game_data["size_on_disk"] = size_on_disk

            if appid and appid not in ("0", "N/A", "unknown"):
                game_data["update_status"] = UPDATE_STATUS["CHECKING"]
            else:
                game_data["update_status"] = UPDATE_STATUS["CANNOT_DETERMINE"]

            return game_data

        except Exception as e:
            logger.error(
                f"Error collecting game data for {game_name}: {e}", exc_info=True
            )
            return None

    def _parse_acf_for_appid(self, library_path, game_name):
        """Parse ACF files to find the AppID for a given game name."""
        appmanifest_path = None
        appid = None

        steamapps_path = os.path.join(library_path, "steamapps")
        if os.path.exists(steamapps_path):
            logger.debug(f"Looking for ACF match for game: '{game_name}'")
            try:
                with os.scandir(steamapps_path) as entries:
                    for entry in entries:
                        if self._scan_cancelled:
                            return None, None
                        try:
                            if not (
                                entry.name.startswith("appmanifest_")
                                and entry.name.endswith(".acf")
                            ):
                                continue
                            test_manifest_path = entry.path

                            try:
                                with open(
                                    test_manifest_path, "r", encoding="utf-8"
                                ) as f:
                                    content = f.read()
                                    match = re.search(
                                        r'"installdir"\s+"([^"]+)"', content
                                    )
                                    if match:
                                        installdir = match.group(1)
                                        logger.debug(
                                            f"  Checking {entry.name}: installdir='{installdir}'"
                                        )

                                        if installdir == game_name or (
                                            installdir.lower() == game_name.lower()
                                        ):
                                            appmanifest_path = test_manifest_path
                                            appid = entry.name.replace(
                                                "appmanifest_", ""
                                            ).replace(".acf", "")
                                            logger.debug(
                                                f"  ✓ Match found! AppID: {appid}"
                                            )
                                            logger.debug(
                                                f"Successfully determined AppID for '{game_name}': {appid}"
                                            )
                                            break
                            except (OSError, IOError, PermissionError):
                                logger.debug(
                                    f"  Error reading {entry.name}: file may be in use or inaccessible"
                                )
                                continue
                        except (OSError, FileNotFoundError, PermissionError):
                            continue
            except OSError as e:
                logger.debug(f"  Error scanning steamapps directory: {e}")

        return appmanifest_path, appid

    @staticmethod
    def _parse_acf_for_metadata(appmanifest_path, game_data):
        """Parse ACF file for metadata like name, buildid, and size."""
        acf_size_available = False
        try:
            with open(appmanifest_path, "r", encoding="utf-8") as f:
                content = f.read()

                name_match = re.search(r'"name"\s+"([^"]+)"', content)
                if name_match:
                    game_data["game_name"] = name_match.group(1)

                buildid_match = re.search(r'"buildid"\s+"([^"]+)"', content)
                if buildid_match:
                    game_data["buildid"] = buildid_match.group(1)

                lastupdated_match = re.search(r'"LastUpdated"\s+"([^"]+)"', content)
                if lastupdated_match:
                    game_data["last_updated"] = lastupdated_match.group(1)

                sizeon_disk_match = re.search(r'"SizeOnDisk"\s+"([^"]+)"', content)
                if sizeon_disk_match:
                    acf_size = int(sizeon_disk_match.group(1))
                    if acf_size > 0:
                        game_data["size_on_disk"] = acf_size
                        acf_size_available = True
                        logger.debug(
                            f"Using ACF SizeOnDisk for {game_data['game_name']}: {acf_size} bytes"
                        )
        except Exception as e:
            logger.debug(f"Could not parse ACF file {appmanifest_path}: {e}")

        return acf_size_available

    def clear_library(self):
        """Clear all games from the library"""
        logger.info("Clearing entire game library")
        self.games.clear()
        self.filtered_games.clear()
        self.selected_game = None
        self.library_updated.emit()

    @staticmethod
    def import_library(file_path):
        """Import library from a file"""
        # TODO: Implement library import
        logger.info(f"Importing library from: {file_path}")
        return False

    def get_library_stats(self):
        """Get statistics about the game library"""
        total_games = len(self.games)
        total_size = sum(game.get("size_on_disk", 0) for game in self.games)

        return {
            "total_games": total_games,
            "total_size": total_size,
            "filtered_count": len(self.filtered_games),
        }

    def cleanup(self):
        """Clean up GameManager resources"""
        logger.info("Cleaning up GameManager")

        self.cancel_update_checks()

        self._scan_cancelled = True
        if self.scan_runner is not None:
            try:
                self.scan_runner.stop(wait_ms=0, terminate_on_timeout=False)
            except Exception as e:
                logger.debug(f"Error stopping scan runner during cleanup: {e}")
            self.scan_runner = None

        self.games.clear()
        self.filtered_games.clear()
        self.selected_game = None
        self._games_to_check = []

    def cancel_update_checks(self):
        """Cancel any in-progress update checks and clean up task/runner references."""
        if self.manifest_check_task is not None:
            try:
                self.manifest_check_task.stop()
            except Exception as e:
                logger.debug(f"Error stopping manifest check task: {e}")

        if self.manifest_check_runner is not None:
            try:
                self.manifest_check_runner.stop(wait_ms=0, terminate_on_timeout=False)
            except Exception as e:
                logger.debug(f"Error stopping manifest check runner: {e}")

        self.manifest_check_task = None
        self.manifest_check_runner = None
        self._games_to_check = []

    def get_uninstall_confirmation_message(self, game_data):
        """
        Build a confirmation message for uninstalling a game.
        Returns a string with the confirmation message.
        """
        game_name = game_data.get("game_name", "Unknown")
        install_path = game_data.get("install_path")
        appid = game_data.get("appid", "0")

        import os
        import platform

        from core.steam_helpers import find_steam_install, get_steam_libraries

        confirm_msg = f"Are you sure you want to uninstall '{game_name}'?\n\n"
        is_accela_install = game_data.get("is_accela_install", False)

        if not appid or appid in ("0", "N/A", "unknown"):
            confirm_msg += "⚠️ WARNING: AppID is unknown for this game.\n"
            if platform.system() == "Linux":
                confirm_msg += "Compatdata and saves WILL NOT be removed.\n"
            elif platform.system() == "Windows" and is_accela_install:
                confirm_msg += "GreenLuma AppList files WILL NOT be removed.\n"
            confirm_msg += "\n"

        confirm_msg += "This will permanently delete:\n"
        confirm_msg += f"• Game folder: {install_path}\n"

        if appid and appid not in ("0", "N/A", "unknown"):
            confirm_msg += f"• Steam app manifest ({appid}.acf)\n"

        if (
            platform.system() == "Linux"
            and appid
            and appid not in ("0", "N/A", "unknown")
        ):
            steam_libraries = get_steam_libraries()
            if steam_libraries:
                steam_dir = steam_libraries[0]
                compatdata_path = os.path.join(
                    steam_dir, "steamapps", "compatdata", appid
                )
                userdata_path = os.path.join(steam_dir, "userdata")

                if os.path.exists(compatdata_path):
                    confirm_msg += (
                        f"• Proton/Wine compatibility data: {compatdata_path}\n"
                    )

                if os.path.exists(userdata_path):
                    has_saves = False
                    try:
                        for user_dir in os.listdir(userdata_path):
                            user_path = os.path.join(userdata_path, user_dir)
                            if os.path.isdir(user_path):
                                saves_path = os.path.join(user_path, appid, "remote")
                                if os.path.exists(saves_path):
                                    has_saves = True
                                    break
                    except OSError:
                        pass

                    if has_saves:
                        confirm_msg += "• Steam Cloud saves from userdata folders\n"
        elif (
            platform.system() == "Windows"
            and is_accela_install
            and appid
            and appid not in ("0", "N/A", "unknown")
        ):
            wrapper_mode_enabled = is_greenluma_wrapper_mode_enabled()
            if not wrapper_mode_enabled:
                confirm_msg += (
                    "• GreenLuma AppList cleanup skipped (Wrapper Mode is disabled)\n"
                )
            else:
                steam_path = find_steam_install()
                if steam_path:
                    app_list_dir = os.path.join(steam_path, "AppList")
                    if os.path.exists(app_list_dir):
                        try:
                            appid_str = str(appid)
                            dlc_ids = self._collect_known_dlc_ids(game_data)
                            if not dlc_ids:
                                dlc_ids = (
                                    self._infer_selected_dlcs_from_applist_and_manifest(
                                        appid_str
                                    )
                                )

                            app_ids_to_check = [appid_str, *dlc_ids]
                            files_by_id = self._find_applist_files_for_ids(
                                app_list_dir, app_ids_to_check
                            )

                            found_appid_files = files_by_id.get(appid_str, [])
                            found_dlc_files = []
                            for dlc_id in dlc_ids:
                                found_dlc_files.extend(files_by_id.get(str(dlc_id), []))

                            if found_appid_files:
                                confirm_msg += (
                                    "• GreenLuma AppList main file(s): "
                                    f"{', '.join(found_appid_files)}\n"
                                )
                            if found_dlc_files:
                                confirm_msg += (
                                    "• GreenLuma AppList DLC file(s): "
                                    f"{', '.join(found_dlc_files)}\n"
                                )
                        except OSError:
                            pass

        confirm_msg += "\nThis action cannot be undone!"
        return confirm_msg

    def uninstall_game(
        self,
        game_data,
        remove_compatdata=False,
        remove_saves=False,
        remove_from_library=False,
        remove_shortcuts=False,
    ):
        """
        Uninstall a game by removing its folder, ACF file, and optionally compatdata/saves.
        Returns (success: bool, error_message: str)
        """
        game_name = game_data.get("game_name", "Unknown")
        install_path = game_data.get("install_path")
        library_path = game_data.get("library_path")
        appid = game_data.get("appid", "0")

        import os
        import platform

        try:
            if install_path and os.path.exists(install_path):
                import shutil

                shutil.rmtree(install_path)
                logger.info(f"Removed game folder: {install_path}")

            if library_path and appid != "N/A":
                acf_path = os.path.join(
                    library_path, "steamapps", f"appmanifest_{appid}.acf"
                )
                if os.path.exists(acf_path):
                    os.remove(acf_path)
                    logger.info(f"Removed ACF file: {acf_path}")

            if (
                game_data.get("is_accela_install")
                and appid
                and appid not in ("0", "N/A", "unknown")
            ):
                try:
                    depot_file = Path(get_base_path()) / "depots" / f"{appid}.depot"
                    if depot_file.exists():
                        depot_file.unlink()
                        logger.info(f"Removed depot file: {depot_file}")
                except Exception as e:
                    logger.warning(
                        f"Failed to remove depot file for appid {appid}: {e}"
                    )

            if platform.system() == "Linux":
                self._remove_linux_game_data(appid, remove_compatdata, remove_saves)

                if remove_shortcuts:
                    self._remove_linux_shortcuts_and_icons(appid)

                if (
                    remove_from_library
                    and appid
                    and appid not in ("0", "N/A", "unknown")
                ):
                    config_path = get_user_config_path()
                    if config_path.exists():
                        remove_additional_app(config_path, str(appid))
            elif platform.system() == "Windows":
                self._remove_windows_game_data(appid, game_data)

            self.remove_game(appid)

            return True, None

        except Exception as e:
            error_msg = f"Error uninstalling game {game_name}: {e}"
            logger.error(error_msg)
            return False, str(e)

    @staticmethod
    def _remove_linux_game_data(appid, remove_compatdata, remove_saves):
        """
        Remove Linux-specific game data (compatdata and Steam Cloud saves).
        """
        import os

        from core.steam_helpers import get_steam_libraries

        if not appid or appid in ("0", "N/A", "unknown"):
            logger.warning(
                f"Skipping compatdata/saves removal for invalid appid: {appid}"
            )
            return

        if not str(appid).isdigit():
            logger.error(
                f"Invalid appid format: {appid}. Must be numeric. Skipping compatdata/saves removal."
            )
            return

        steam_libraries = get_steam_libraries()
        if not steam_libraries:
            return

        steam_dir = steam_libraries[0]

        if remove_compatdata:
            compatdata_path = os.path.join(steam_dir, "steamapps", "compatdata", appid)
            if os.path.exists(compatdata_path):
                try:
                    import shutil

                    shutil.rmtree(compatdata_path)
                    logger.info(f"Removed compatdata: {compatdata_path}")
                except Exception as e:
                    logger.warning(
                        f"Failed to remove compatdata {compatdata_path}: {e}"
                    )

        if remove_saves:
            userdata_path = os.path.join(steam_dir, "userdata")
            if os.path.exists(userdata_path):
                try:
                    for user_dir in os.listdir(userdata_path):
                        user_path = os.path.join(userdata_path, user_dir)
                        if os.path.isdir(user_path):
                            saves_path = os.path.join(user_path, appid, "remote")
                            if os.path.exists(saves_path):
                                import shutil

                                shutil.rmtree(saves_path)
                                logger.info(
                                    f"Removed saves for user {user_dir}: {saves_path}"
                                )
                except Exception as e:
                    logger.warning(f"Failed to remove saves: {e}")

    @staticmethod
    def _remove_linux_shortcuts_and_icons(appid):
        """
        Remove Linux desktop shortcuts and icons created by ApplicationShortcutsTask.
        """
        import os
        from pathlib import Path

        if not appid or appid in ("0", "N/A", "unknown"):
            logger.warning(
                f"Skipping shortcuts/icons removal for invalid appid: {appid}"
            )
            return

        if not str(appid).isdigit():
            logger.error(
                f"Invalid appid format: {appid}. Must be numeric. Skipping shortcuts/icons removal."
            )
            return

        try:
            desktop_dir = Path.home() / ".local" / "share" / "applications"
            if desktop_dir.exists():
                desktop_files_removed = 0
                for desktop_file in desktop_dir.glob("*.desktop"):
                    try:
                        with open(desktop_file, "r", encoding="utf-8") as f:
                            content = f.read()
                            if f"steam://rungameid/{appid}" in content:
                                os.remove(desktop_file)
                                logger.info(f"Removed desktop entry: {desktop_file}")
                                desktop_files_removed += 1
                    except OSError as e:
                        logger.warning(
                            f"Error reading desktop file {desktop_file}: {e}"
                        )

                if desktop_files_removed == 0:
                    logger.info(f"No desktop entries found for AppID {appid}")

            icon_base = Path.home() / ".local" / "share" / "icons" / "hicolor"
            if icon_base.exists():
                icon_name = f"steam_icon_{appid}.png"
                icons_removed = 0

                for size_dir in icon_base.glob("*x*"):
                    if size_dir.is_dir():
                        apps_dir = size_dir / "apps"
                        if apps_dir.exists():
                            icon_path = apps_dir / icon_name
                            if icon_path.exists():
                                try:
                                    os.remove(icon_path)
                                    logger.info(f"Removed icon: {icon_path}")
                                    icons_removed += 1
                                except OSError as e:
                                    logger.warning(
                                        f"Failed to remove icon {icon_path}: {e}"
                                    )

                if icons_removed == 0:
                    logger.info(f"No icons found for AppID {appid}")

        except OSError as e:
            logger.error(
                f"Failed to remove Linux shortcuts and icons for AppID {appid}: {e}"
            )

    def _remove_windows_game_data(self, appid, game_data):
        """
        Remove Windows-specific game data (GreenLuma AppList files).
        """
        import os

        from core.steam_helpers import (
            find_steam_install,
            remove_greenluma_applist_mapping,
        )

        if not game_data.get("is_accela_install"):
            logger.debug("Skipping GreenLuma cleanup for non-ACCELA install")
            return

        if not is_greenluma_wrapper_mode_enabled():
            logger.debug(
                "GreenLuma wrapper mode is disabled, skipping AppList cleanup"
            )
            return

        if not appid or appid in ("0", "N/A", "unknown"):
            logger.warning(
                f"Skipping GreenLuma AppList cleanup for invalid appid: {appid}"
            )
            return

        if not str(appid).isdigit():
            logger.error(
                f"Invalid appid format: {appid}. Must be numeric. Skipping GreenLuma cleanup."
            )
            return

        steam_path = find_steam_install()
        if not steam_path:
            logger.warning(
                "Could not find Steam installation path. Skipping GreenLuma AppList cleanup."
            )
            return

        app_list_dir = os.path.join(steam_path, "AppList")
        if not os.path.exists(app_list_dir):
            logger.info(
                "AppList directory does not exist. No GreenLuma files to clean up."
            )
            return

        logger.info(f"Scanning GreenLuma AppList directory: {app_list_dir}")

        self._find_and_delete_greenluma_files(app_list_dir, appid)
        self._remove_dlc_files(app_list_dir, game_data, appid)
        remove_greenluma_applist_mapping(steam_path, appid)

    @staticmethod
    def _find_and_delete_greenluma_files(app_list_dir, appid):
        """Find and delete GreenLuma files for the given AppID."""
        files_to_delete = []
        all_files_data = []

        try:
            for filename in os.listdir(app_list_dir):
                if filename.lower().endswith(".txt"):
                    filepath = os.path.join(app_list_dir, filename)
                    try:
                        with open(filepath, "r", encoding="utf-8") as f:
                            content = f.read().strip()
                            all_files_data.append((filename, filepath, content))

                            if content == str(appid):
                                files_to_delete.append((filename, filepath))
                                logger.info(
                                    f"Found GreenLuma file to delete: {filename} (contains AppID {appid})"
                                )
                    except OSError as e:
                        logger.warning(f"Error reading AppList file {filepath}: {e}")
        except OSError as e:
            logger.error(f"Error scanning AppList directory {app_list_dir}: {e}")
            return

        for filename_to_delete, filepath in files_to_delete:
            try:
                os.remove(filepath)
                logger.info(f"Deleted GreenLuma file: {filepath}")
            except OSError as e:
                logger.warning(f"Failed to delete GreenLuma file {filepath}: {e}")

        remaining_files = [
            (fname, fpath, fcontent)
            for fname, fpath, fcontent in all_files_data
            if fpath not in [f[1] for f in files_to_delete]
        ]

        def extract_number(fname):
            match = re.match(r"^(\d+)\.txt$", fname)
            return int(match.group(1)) if match else 0

        remaining_files.sort(key=lambda x: extract_number(x[0]))

        for index, (old_filename, old_filepath, content) in enumerate(remaining_files):
            new_filename = f"{index}.txt"
            new_filepath = os.path.join(app_list_dir, new_filename)

            if old_filename != new_filename:
                try:
                    os.rename(old_filepath, new_filepath)
                    logger.debug(
                        f"Renamed GreenLuma file: {old_filename} -> {new_filename}"
                    )
                except OSError as e:
                    logger.warning(
                        f"Failed to rename {old_filename} to {new_filename}: {e}"
                    )

        logger.info(
            f"GreenLuma AppList cleanup complete. Removed {len(files_to_delete)} file(s)."
        )

    @staticmethod
    def _collect_known_dlc_ids(game_data):
        """Collect DLC IDs from in-memory game data fields."""
        selected_dlcs = game_data.get("selected_dlcs") or []
        dlc_map = game_data.get("dlcs", {})
        if not isinstance(dlc_map, dict):
            dlc_map = {}

        dlc_ids = []
        seen = set()

        for dlc_id in selected_dlcs:
            dlc_id_str = str(dlc_id).strip()
            if not dlc_id_str or dlc_id_str in seen:
                continue
            seen.add(dlc_id_str)
            dlc_ids.append(dlc_id_str)

        for dlc_id in dlc_map:
            dlc_id_str = str(dlc_id).strip()
            if not dlc_id_str or dlc_id_str in seen:
                continue
            seen.add(dlc_id_str)
            dlc_ids.append(dlc_id_str)

        return dlc_ids

    @staticmethod
    def _find_applist_files_for_ids(app_list_dir, app_ids):
        """Return a mapping {appid: [filename, ...]} for matching AppList .txt files."""
        target_ids = {str(app_id).strip() for app_id in app_ids if str(app_id).strip()}
        files_by_id = {app_id: [] for app_id in target_ids}
        if not target_ids:
            return files_by_id

        for filename in os.listdir(app_list_dir):
            if not filename.lower().endswith(".txt"):
                continue

            filepath = os.path.join(app_list_dir, filename)
            try:
                with open(filepath, "r", encoding="utf-8") as file_handle:
                    content = file_handle.read().strip()
                if content in files_by_id:
                    files_by_id[content].append(filename)
            except OSError:
                continue

        for file_list in files_by_id.values():
            file_list.sort()

        return files_by_id

    def _read_manifest_dlc_ids(self, appid):
        """
        Best-effort read of DLC IDs from the local manifest ZIP for the given appid.
        Returns [] if no usable manifest is available.
        """
        appid_str = str(appid).strip()
        if not appid_str.isdigit():
            return []

        manifests_dir = Path(get_base_path()) / "morrenus_manifests"
        manifest_zip = manifests_dir / f"accela_fetch_{appid_str}.zip"
        if not manifest_zip.exists():
            return []

        try:
            with zipfile.ZipFile(manifest_zip, "r") as zip_ref:
                lua_files = [
                    name for name in zip_ref.namelist() if name.endswith(".lua")
                ]
                if not lua_files:
                    return []

                lua_content = zip_ref.read(lua_files[0]).decode(
                    "utf-8", errors="ignore"
                )
        except (OSError, zipfile.BadZipFile, RuntimeError):
            return []

        app_matches = list(
            re.finditer(r"addappid\((.*?)\)(.*)", lua_content, re.IGNORECASE)
        )
        if len(app_matches) < 2:
            return []

        first_args = [arg.strip() for arg in app_matches[0].group(1).strip().split(",")]
        if not first_args:
            return []

        first_appid = first_args[0].strip('"')
        if first_appid != appid_str:
            return []

        dlc_ids = []
        seen = set()
        for match in app_matches[1:]:
            args = [arg.strip() for arg in match.group(1).strip().split(",")]
            if not args:
                continue

            candidate_id = args[0].strip('"')
            has_depot_key = len(args) > 2 and bool(args[2].strip('"'))
            if has_depot_key:
                continue
            if not candidate_id.isdigit():
                continue
            if candidate_id in seen:
                continue

            seen.add(candidate_id)
            dlc_ids.append(candidate_id)

        return dlc_ids

    def _infer_selected_dlcs_from_applist_and_manifest(self, appid):
        """
        Best-effort inference for old installs:
        intersect local manifest DLC IDs with IDs currently present in AppList.
        """
        appid_str = str(appid).strip()
        if not appid_str.isdigit():
            return []

        steam_path = find_steam_install()
        if not steam_path:
            return []

        app_list_dir = os.path.join(steam_path, "AppList")
        if not os.path.exists(app_list_dir):
            return []

        try:
            files_by_id = self._find_applist_files_for_ids(app_list_dir, [appid_str])
            if not files_by_id.get(appid_str):
                return []
        except OSError:
            return []

        manifest_dlc_ids = self._read_manifest_dlc_ids(appid_str)
        if not manifest_dlc_ids:
            return []

        try:
            files_by_id = self._find_applist_files_for_ids(
                app_list_dir, manifest_dlc_ids
            )
        except OSError:
            return []

        return [dlc_id for dlc_id in manifest_dlc_ids if files_by_id.get(str(dlc_id))]

    def _remove_dlc_files(self, app_list_dir, game_data, appid):
        """Remove DLC files from the AppList directory."""
        dlc_ids = self._collect_known_dlc_ids(game_data)
        if not dlc_ids:
            dlc_ids = self._infer_selected_dlcs_from_applist_and_manifest(appid)

        if not dlc_ids:
            return

        logger.info(f"Removing {len(dlc_ids)} DLC files from AppList directory.")
        for dlc_id in dlc_ids:
            self._find_and_delete_greenluma_files(app_list_dir, dlc_id)
