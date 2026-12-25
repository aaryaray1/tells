import contourpy
import numpy as np
from scipy.ndimage import binary_closing, gaussian_filter, label

CELL = 75
MARGIN = 600
MIN_VISITS = 3
MIN_ISLAND = 40

QUERY = """
select floor((x - $left) / $cell)::int as cx, floor((y - $top) / $cell)::int as cy, count(*) as n
from positions join matches using (series, session, game)
where map = $map and x between $left and $right and y between $top and $bottom
group by all
"""


def frame_of(con, name):
    low_x, low_y, high_x, high_y = con.execute(
        "select min(min_x), min(min_y), max(max_x), max(max_y) from matches where map = $map", {"map": name}
    ).fetchall()[0]
    return {"left": low_x - MARGIN, "top": low_y - MARGIN, "right": high_x + MARGIN, "bottom": high_y + MARGIN}


def visits(con, name, frame):
    shape = (int((frame["bottom"] - frame["top"]) // CELL) + 1, int((frame["right"] - frame["left"]) // CELL) + 1)
    grid = np.zeros(shape)
    for cx, cy, n in con.execute(QUERY, {"map": name, "cell": CELL, **frame}).fetchall():
        grid[cy, cx] = n
    return grid


def outline(grid, left=0.0, top=0.0):
    walked = binary_closing(np.pad(grid >= MIN_VISITS, 3), iterations=2)
    islands, _ = label(walked, structure=np.ones((3, 3)))
    walked &= np.bincount(islands.ravel())[islands] >= MIN_ISLAND
    smooth = gaussian_filter(walked.astype(float), 0.8)
    rings = []
    for line in contourpy.contour_generator(z=smooth).lines(0.45):
        if len(line) >= 16:
            points = (line - 3 + 0.5) * CELL + (left, top)
            rings.append([(round(float(x)), round(float(y))) for x, y in points[::2]])
    return rings


def svg_path(rings):
    return "".join("M" + "L".join(f"{x} {y}" for x, y in ring) + "Z" for ring in rings)


def describe_map(con, name):
    frame = frame_of(con, name)
    rings = outline(visits(con, name, frame), frame["left"], frame["top"])
    return {"map": name, **frame, "path": svg_path(rings)}
