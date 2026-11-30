import pandas as pd
import pytest

from qaequilibrae.modules.processing_provider.paths_procedures.shortest_path import (
    PathSegment,
    ShortestPathError,
    ShortestPathResult,
    compute_shortest_path,
    parse_excluded_link_ids,
)


def test_parse_excluded_link_ids():
    assert parse_excluded_link_ids(" 4, 14,  20 ") == (4, 14, 20)
    assert parse_excluded_link_ids(" ") == ()


def test_parse_excluded_link_ids_rejects_non_integers():
    with pytest.raises(ShortestPathError, match="integers"):
        parse_excluded_link_ids("4, not-a-link")


def test_shortest_path_result_preserves_path_order_and_cost():
    result = ShortestPathResult(
        (
            PathSegment(link_id=14, a_node=1, b_node=2, direction=1, cost=2.5),
            PathSegment(link_id=4, a_node=2, b_node=6, direction=-1, cost=3.0),
        )
    )

    assert result.link_ids == (14, 4)
    assert result.total_cost == 5.5


def test_shortest_path_maps_reverse_direction_and_exclusions():
    network = pd.DataFrame(
        {
            "link_id": [10, 20, 30],
            "a_node": [1, 2, 1],
            "b_node": [2, 3, 3],
            "direction": [0, 0, 0],
            "modes": ["c", "c", "c"],
            "distance": [1.0, 1.0, 8.0],
            "distance_ab": [1.0, 1.0, 8.0],
            "distance_ba": [3.0, 2.0, 8.0],
        }
    )

    result = compute_shortest_path(network, "c", "distance", 3, 1)
    assert result.segments == (PathSegment(20, 3, 2, -1, 2.0), PathSegment(10, 2, 1, -1, 3.0))

    result = compute_shortest_path(network, "c", "distance", 3, 1, excluded_link_ids=[20])
    assert result.segments == (PathSegment(30, 3, 1, -1, 8.0),)
