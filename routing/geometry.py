import numpy as np
from numpy.typing import ArrayLike

EARTH_RADIUS_MILES = 3958.8
MILES_PER_DEGREE_LATITUDE = 69.0
PROJECTION_CHUNK_SIZE = 64


def haversine_miles(
    lat1: ArrayLike, lon1: ArrayLike, lat2: ArrayLike, lon2: ArrayLike
) -> np.ndarray:
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def cumulative_miles(points: np.ndarray) -> np.ndarray:
    steps = haversine_miles(points[:-1, 0], points[:-1, 1], points[1:, 0], points[1:, 1])
    return np.concatenate(([0.0], np.cumsum(steps)))


def resample(points: np.ndarray, step_miles: float) -> tuple[np.ndarray, np.ndarray]:
    miles = cumulative_miles(points)
    marks = np.append(np.arange(0.0, max(miles[-1], step_miles), step_miles), miles[-1])
    latitudes = np.interp(marks, miles, points[:, 0])
    longitudes = np.interp(marks, miles, points[:, 1])
    return np.column_stack((latitudes, longitudes)), marks


def padded_bounds(points: np.ndarray, padding_miles: float) -> tuple[float, float, float, float]:
    south, west = points.min(axis=0)
    north, east = points.max(axis=0)
    widest_latitude = np.radians(max(abs(south), abs(north)))
    lat_padding = padding_miles / MILES_PER_DEGREE_LATITUDE
    lon_padding = padding_miles / (MILES_PER_DEGREE_LATITUDE * np.cos(widest_latitude))
    return south - lat_padding, west - lon_padding, north + lat_padding, east + lon_padding


def near_path(
    path: np.ndarray, path_miles: np.ndarray, targets: np.ndarray, radius_miles: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    candidates = np.flatnonzero(_in_path_cells(path, targets, radius_miles))
    miles, offsets = _nearest_on_path(path, path_miles, targets[candidates])
    within = offsets <= radius_miles
    return candidates[within], miles[within], offsets[within]


def _in_path_cells(path: np.ndarray, targets: np.ndarray, radius_miles: float) -> np.ndarray:
    widest_latitude = np.radians(np.abs(path[:, 0]).max())
    cell_degrees = radius_miles / (MILES_PER_DEGREE_LATITUDE * np.cos(widest_latitude))
    path_cells = {
        (row + d_row, col + d_col)
        for row, col in np.floor(path / cell_degrees).astype(int).tolist()
        for d_row in (-1, 0, 1)
        for d_col in (-1, 0, 1)
    }
    target_cells = np.floor(targets / cell_degrees).astype(int).tolist()
    return np.array([tuple(cell) in path_cells for cell in target_cells], dtype=bool)


def _nearest_on_path(
    path: np.ndarray, path_miles: np.ndarray, targets: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    nearest = np.empty(len(targets), dtype=int)
    path_y = path[:, 0] * MILES_PER_DEGREE_LATITUDE
    path_x = path[:, 1] * MILES_PER_DEGREE_LATITUDE * np.cos(np.radians(path[:, 0]))
    for start in range(0, len(targets), PROJECTION_CHUNK_SIZE):
        chunk = targets[start : start + PROJECTION_CHUNK_SIZE]
        y = chunk[:, None, 0] * MILES_PER_DEGREE_LATITUDE
        x = chunk[:, None, 1] * MILES_PER_DEGREE_LATITUDE * np.cos(np.radians(path[None, :, 0]))
        nearest[start : start + len(chunk)] = ((y - path_y) ** 2 + (x - path_x) ** 2).argmin(axis=1)
    offsets = haversine_miles(targets[:, 0], targets[:, 1], path[nearest, 0], path[nearest, 1])
    return path_miles[nearest], offsets
