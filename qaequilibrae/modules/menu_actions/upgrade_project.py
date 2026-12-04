"""Upgrade a copy of an older project before opening it with AequilibraE 2."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import mkdtemp

from qgis.PyQt.QtWidgets import QMessageBox

MIGRATION_GUIDE = "https://www.aequilibrae.com/latest/python/aequilibrae2_0.html"
NETWORK_DB = "project_database.sqlite"
TRANSIT_DB = "public_transport.sqlite"
RESULTS_DB = "results_database.sqlite"


def prepare_project(qgis_project, base: Path) -> Path | None:
    """Return the project to open, or None if the user cancels or the upgrade fails."""
    base = base.resolve()
    if not (base / NETWORK_DB).is_file():
        return base

    from aequilibrae.project import MigrationManager

    network = MigrationManager(MigrationManager.network_migration_file)
    transit = MigrationManager(MigrationManager.transit_migration_file)
    folders = [*(db.parent for db in sorted(base.glob(f"scenarios/*/{NETWORK_DB}"))), base]
    copy = None
    try:
        outdated = [
            folder.relative_to(base)
            for folder in folders
            if _needs_upgrade(folder / NETWORK_DB, network) or _needs_upgrade(folder / TRANSIT_DB, transit)
        ]
        if not outdated:
            return base

        answer = QMessageBox.question(
            None,
            "Upgrade AequilibraE project",
            f"{base} needs a database upgrade. QAEQuilibraE will upgrade a copy in the same parent folder. "
            "The original will not change.\n\n"
            "Close the project in other applications before you continue. "
            "Follow the AequilibraE 2 migration guide to prepare the databases and convert legacy matrices.\n"
            f"{MIGRATION_GUIDE}\n\nUpgrade a copy now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None

        copy = Path(mkdtemp(prefix=f"{base.name}-aeq2-", dir=base.parent))
        shutil.copytree(base, copy, dirs_exist_ok=True)
        for relative in outdated:
            _upgrade_scenario(copy / relative, network, transit, is_child=relative != Path("."))
    except Exception as error:
        if copy is not None:
            shutil.rmtree(copy, ignore_errors=True)
        qgis_project.iface_error_message(
            f"{error}\n\nSee the AequilibraE 2 migration guide: {MIGRATION_GUIDE}",
            "Could not prepare the project",
        )
        return None
    return copy


def _needs_upgrade(path, manager):
    if not path.is_file():
        return False
    # The rc2 migration manager can initialize the migrations table during inspection.
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='migrations' AND type='table'").fetchone():
            return True
        complete = {
            row[0] for row in connection.execute("SELECT id FROM migrations WHERE status IN ('APPLIED', 'SKIPPED')")
        }
        return not complete.issuperset(manager.migrations)


def _upgrade_scenario(folder, network, transit, *, is_child):
    from aequilibrae.utils.db_utils import ConnectionClosure

    transit_path = folder / TRANSIT_DB
    results_path = folder / RESULTS_DB
    if _needs_upgrade(folder / NETWORK_DB, network):
        # Migration 011 can move legacy results into a new database.
        results_path.touch(exist_ok=True)
    closure = ConnectionClosure(
        folder / NETWORK_DB,
        transit_path=transit_path if transit_path.is_file() else None,
        results_path=results_path if results_path.is_file() else None,
    )
    try:
        # Network migration 011 requires transit migration 004 to be complete.
        if transit_path.is_file():
            transit.upgrade(closure)
        # rc2 refreshes root-only triggers even when it upgrades a child scenario.
        # Give those triggers a table during the migration, then restore the child schema.
        with closure.db_connection as connection:
            temporary_table = (
                is_child
                and not connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='scenarios' AND type='table'"
                ).fetchone()
            )
            if temporary_table:
                connection.execute("CREATE TABLE scenarios (scenario_name TEXT UNIQUE NOT NULL, description TEXT)")
        network.upgrade(closure)
        if temporary_table:
            with closure.db_connection as connection:
                connection.execute("DROP TABLE scenarios")
    finally:
        closure.close()
