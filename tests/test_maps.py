import re

import duckdb
import numpy as np
import pytest

from tells.maps import describe_map, frame_of, outline, svg_path, visits


@pytest.fixture
def map_data():
    with duckdb.connect() as con:
        con.execute("""
            create table matches (
                series varchar, session integer, game varchar, map varchar,
                min_x integer, min_y integer, max_x integer, max_y integer
            )
        """)
        con.execute("""
            create table positions (series varchar, session integer, game varchar, x integer, y integer)
        """)
        con.executemany("insert into matches values (?, ?, ?, ?, ?, ?, ?, ?)", [
            ("series", 1, "game", "map-a", 1000, -800, 3500, 1000),
            ("series", 2, "game", "map-a", 1100, -900, 4000, 1400),
            ("series", 3, "game", "map-b", -5000, -5000, 9000, 9000),
        ])

        def at_cell(cx, cy, sessions):
            return [("series", session, "game", 400 + cx * 75 + 37, -1500 + cy * 75 + 37)
                    for session in sessions]

        rows = []
        for cy in range(7, 25):
            for cx in range(8, 28):
                if 14 <= cx < 21 and 12 <= cy < 19:
                    rows.extend(at_cell(cx, cy, [3, 3, 3]))
                else:
                    rows.extend(at_cell(cx, cy, [1, 1, 2]))
        rows.extend(at_cell(36, 12, [1, 1, 2]))
        for cy in range(28, 32):
            for cx in range(43, 47):
                rows.extend(at_cell(cx, cy, [1, 2]))
        rows.extend([("unmatched", 1, "game", 1600, -500)] * 3)
        con.executemany("insert into positions values (?, ?, ?, ?, ?)", rows)
        yield con


def path_rings(path):
    return [[tuple(map(int, point.split())) for point in ring.split("L")]
            for ring in re.findall(r"M([^Z]+)Z", path)]


def filled(rings, x, y):
    crossings = 0
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                crossings += 1
    return crossings % 2 == 1


def test_frame_and_visits_use_matching_maps_sessions_and_cell_axes(map_data):
    frame = frame_of(map_data, "map-a")
    assert frame == {"left": 400, "top": -1500, "right": 4600, "bottom": 2000}

    grid = visits(map_data, "map-a", frame)
    assert grid.shape == (47, 57)
    assert grid[7, 8] == 3
    assert grid[24, 27] == 3
    assert grid[12, 14] == 0
    assert grid[12, 36] == 3
    assert grid[28, 43] == 2
    assert grid.sum() == 933 + 3 + 32


def test_outline_keeps_a_hole_in_the_walked_floor(map_data):
    rings = path_rings(describe_map(map_data, "map-a")["path"])
    assert len(rings) == 2
    assert filled(rings, 1150, -800)
    assert not filled(rings, 1700, -350)


@pytest.mark.xfail(strict=True, reason="Closing fills a 225 cm by 225 cm hole.")
def test_outline_keeps_a_three_cell_wide_hole():
    grid = np.zeros((25, 30))
    grid[3:22, 3:25] = 3
    grid[10:13, 12:15] = 0
    rings = outline(grid)
    assert filled(rings, 500, 500)
    assert not filled(rings, 1012, 862)


def test_outline_drops_isolated_and_under_visited_specks(map_data):
    rings = path_rings(describe_map(map_data, "map-a")["path"])
    assert filled(rings, 1150, -800)
    assert not filled(rings, 3137, -563)
    assert not filled(rings, 3737, 637)
    assert len(rings) == 2


def test_outline_drops_a_small_island_far_from_the_floor():
    grid = np.zeros((85, 95))
    grid[5:65, 5:65] = 3
    grid[72:76, 75:79] = 3
    rings = outline(grid)
    assert filled(rings, 1000, 1000)
    assert not filled(rings, 5737, 5512)


def test_outline_positions_align_with_the_source_coordinates(map_data):
    shape = describe_map(map_data, "map-a")
    assert {key: shape[key] for key in ("map", "left", "top", "right", "bottom")} == {
        "map": "map-a", "left": 400, "top": -1500, "right": 4600, "bottom": 2000,
    }
    points = [point for ring in path_rings(shape["path"]) for point in ring]
    assert min(x for x, _ in points) == pytest.approx(1000, abs=20)
    assert max(x for x, _ in points) == pytest.approx(2500, abs=20)
    assert min(y for _, y in points) == pytest.approx(-975, abs=20)
    assert max(y for _, y in points) == pytest.approx(375, abs=20)
    assert filled(path_rings(shape["path"]), 1015, -225)
    assert not filled(path_rings(shape["path"]), 985, -225)


def test_empty_visits_have_no_outline_and_svg_path_closes_each_ring():
    assert outline(np.zeros((5, 7))) == []
    assert svg_path([[(1, -2), (3, 4)], [(5, 6), (7, 8)]]) == "M1 -2L3 4ZM5 6L7 8Z"