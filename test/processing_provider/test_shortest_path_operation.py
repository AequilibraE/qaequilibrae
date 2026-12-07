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


def test_shortest_path_uses_physical_ids_and_directions_after_closing_a_link():
    links = pd.DataFrame(
        {
            "link_id": [50, 92, 100],
            "a_node": [10, 30, 10],
            "b_node": [20, 20, 30],
            "direction": [1, -1, 0],
            "modes": ["c", "c", "c"],
            "distance": [2.5, 3.0, 1.0],
        }
    )

    result = compute_shortest_path(links, "c", "distance", 10, 30, excluded_link_ids=[100])

    assert result.segments == (PathSegment(50, 10, 20, 1, 2.5), PathSegment(92, 20, 30, -1, 3.0))
