"""Import GTFS feeds into a project."""

from collections.abc import Callable, Iterable
from typing import Any

from qaequilibrae.modules.common_tools import quote_identifier

TRANSIT_TABLES_TO_CLEAR = (
    "links",
    "nodes",
    "fare_rules",
    "fare_attributes",
    "fare_zones",
    "pattern_mapping",
    "route_links",
    "trips_schedule",
    "trips",
    "routes",
    "stop_connectors",
    "stops",
    "agencies",
)


def import_gtfs_feeds(
    project: Any,
    feeds: Iterable[Any],
    *,
    overwrite: bool = False,
    signal_handler: Callable[[Any], None] | None = None,
) -> None:
    """Optionally clear previous transit records, then import feeds in order."""
    feeds = tuple(feeds)
    if not feeds:
        raise ValueError("Select at least one GTFS feed.")

    with project.transaction():
        if overwrite:
            with project.transit_connection as connection:
                for table in TRANSIT_TABLES_TO_CLEAR:
                    connection.execute(f"DELETE FROM {quote_identifier(table)}")
            with project.db_connection as connection:
                connection.execute("DELETE FROM transit_graph_configs")

        for feed in feeds:
            if signal_handler is not None:
                feed.signal.connect(signal_handler)
            feed.execute_import()
            if overwrite and not feed.select_routes:
                raise ValueError("The replacement feed has no routes for the selected date.")

    if overwrite:
        project.transit.graphs.clear()
