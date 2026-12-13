import logging
import traceback
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from utils.helpers import get_base_path

logger = logging.getLogger(__name__)

try:
    from core.steam_api import batched_get_product_info
except ImportError:
    batched_get_product_info = None


class ManifestCheckTask(QObject):
    """
    Asynchronous task to check game updates by comparing .depot files
    with current Steam API manifest data without updating the database.
    """

    game_update_checked = pyqtSignal(str, str)
    progress = pyqtSignal(int, int)
    batch_progress = pyqtSignal(int, int)
    completed = pyqtSignal()
    error = pyqtSignal(tuple)

    def __init__(self, games_list):
        """
        Args:
            games_list: List of game dictionaries to check
        """
        super().__init__()
        self.games_list = games_list
        self._is_running = False

    def run(self):
        """Run the update checks asynchronously using batched API calls"""
        logger.info(f"Starting async update check for {len(self.games_list)} games")
        self._is_running = True

        try:
            total_games = len(self.games_list)
            checked_games = 0

            valid_games = []
            for game in self.games_list:
                if not self._is_running:
                    logger.debug("Update check task was stopped, exiting")
                    return

                appid = game.get("appid")

                if not appid or appid in ("0", "N/A", "unknown"):
                    logger.debug(f"Skipping update check for invalid appid: {appid}")
                    checked_games += 1
                    self.progress.emit(checked_games, total_games)
                    continue

                valid_games.append(game)

            if not valid_games:
                logger.warning("No valid games to check")
                return

            logger.info(f"Valid games to check: {len(valid_games)}")

            access_tokens = {}
            for game in valid_games:
                appid = game.get("appid")
                depot_file = Path(get_base_path()) / "depots" / f"{appid}.depot"
                if depot_file.exists():
                    try:
                        content = depot_file.read_text().strip()
                        parts = content.split(":", 2)
                        if len(parts) >= 3 and parts[2].strip():
                            access_tokens[appid] = parts[2].strip()
                    except OSError:
                        pass

            appid_list = [game["appid"] for game in valid_games]
            batch_size = 20
            rate_limit_delay = 0.3

            num_batches = (len(appid_list) + batch_size - 1) // batch_size
            logger.info(
                f"Will process {len(appid_list)} appids in {num_batches} batches"
            )

            if batched_get_product_info is None:
                logger.warning(
                    "batched_get_product_info is not available; skipping API fetch and assuming no data."
                )
                batched_results = {}
            else:
                batched_results = batched_get_product_info(
                    appid_list,
                    access_tokens=access_tokens,
                    batch_size=batch_size,
                    rate_limit_delay=rate_limit_delay,
                    is_cancelled=lambda: not self._is_running,
                    request_timeout=10,
                )

            if not self._is_running:
                logger.debug("Update check task was stopped after batched fetch")
                return

            for game in valid_games:
                if not self._is_running:
                    break

                appid = game.get("appid")

                try:
                    update_status = self._check_game_update_with_batched_data(
                        game, batched_results
                    )
                    self.game_update_checked.emit(appid, update_status)

                except Exception as e:
                    logger.error(f"Error checking update for game {appid}: {e}")
                    self.error.emit((type(e), str(e), traceback.format_exc()))
                    self.game_update_checked.emit(appid, "cannot_determine")

                checked_games += 1
                self.progress.emit(checked_games, total_games)

            logger.info("Async update check complete")

        finally:
            self.completed.emit()

    @staticmethod
    def _check_game_update_with_batched_data(game_data, batched_results):
        """
        Check if a game has an update available using pre-fetched batched data.

        This method uses the results from a batched API call to determine if a game
        has an update, comparing the saved manifest ID with the current public manifest ID.

        Args:
            game_data: Dictionary containing game information
            batched_results: Dict mapping appid -> product_info from batched_get_product_info()

        Returns:
            str: Status constant ('update_available', 'up_to_date', 'cannot_determine')
        """
        appid = game_data.get("appid")

        if not appid or appid in ("0", "N/A", "unknown"):
            return "cannot_determine"

        depots_dir = Path(get_base_path()) / "depots"
        depot_file = depots_dir / f"{appid}.depot"

        if not depot_file.exists():
            logger.debug(f"Depot file not found for app {appid}: {depot_file}")
            return "cannot_determine"

        try:
            with open(depot_file, "r") as f:
                content = f.read().strip()
                if ":" not in content:
                    logger.warning(f"Invalid depot file format for {appid}")
                    return "cannot_determine"

                parts = content.split(":", 2)
                if len(parts) == 2:
                    saved_main_depot_id, saved_manifest_id = parts
                elif len(parts) >= 3:
                    saved_main_depot_id, saved_manifest_id, _ = parts
                else:
                    logger.warning(f"Invalid depot file format for {appid}")
                    return "cannot_determine"

                saved_main_depot_id = saved_main_depot_id.strip()
                saved_manifest_id = saved_manifest_id.strip()
        except Exception as e:
            logger.error(f"Error reading depot file {depot_file}: {e}")
            return "cannot_determine"

        try:
            if appid not in batched_results:
                logger.debug(f"App {appid} not found in batched results")
                return "cannot_determine"

            steam_client_data = batched_results[appid]

            if steam_client_data and steam_client_data.get("depots"):
                depots = steam_client_data.get("depots", {})

                if saved_main_depot_id in depots:
                    depot_info = depots[saved_main_depot_id]
                    current_manifest_id = depot_info.get("manifest_id")

                    if current_manifest_id:
                        if saved_manifest_id != current_manifest_id:
                            logger.info(
                                f"Update available for app {appid}: saved={saved_manifest_id}, current={current_manifest_id}"
                            )
                            return "update_available"
                        else:
                            return "up_to_date"
                    else:
                        return "cannot_determine"
                else:
                    return "cannot_determine"
            else:
                return "cannot_determine"

        except Exception as e:
            logger.error(f"Error checking for updates for app {appid}: {e}")
            return "cannot_determine"

    def stop(self):
        """Stop the task"""
        logger.debug("Stopping manifest check task")
        self._is_running = False
