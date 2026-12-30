"""Generates a synthetic 5x5 city road network CSV with a toll avenue and a one-way shortcut."""

import csv
from pathlib import Path


def write_grid(n: int = 5, spacing_m: float = 300.0, output_path: str | Path | None = None) -> Path:
    """Write a synthetic n x n directed road network CSV file."""
    target = Path(output_path) if output_path else Path(__file__).resolve().parent / "roads.csv"
    rows: list[list[object]] = []
    node_id = lambda i, j: f"N{i}_{j}"
    coords: dict[str, tuple[float, float]] = {}

    for i in range(n):
        for j in range(n):
            lat = round(12.90 + i * 0.002, 6)
            lon = round(77.50 + j * 0.002, 6)
            coords[node_id(i, j)] = (lat, lon)

    def add(u: str, v: str, dist: float, speed: float, toll: int, one_way: int, cls: str) -> None:
        lat_u, lon_u = coords[u]
        lat_v, lon_v = coords[v]
        rows.append([u, v, lat_u, lon_u, lat_v, lon_v, round(dist, 2), speed, toll, one_way, cls])

    for i in range(n):
        for j in range(n):
            if j + 1 < n:
                u = node_id(i, j)
                v = node_id(i, j + 1)
                if i == 2:
                    # Faster primary toll avenue across row 2
                    add(u, v, spacing_m, 70, 1, 0, "primary")
                    add(v, u, spacing_m, 70, 1, 0, "primary")
                else:
                    add(u, v, spacing_m, 40, 0, 0, "residential")
                    add(v, u, spacing_m, 40, 0, 0, "residential")
            if i + 1 < n:
                u = node_id(i, j)
                v = node_id(i + 1, j)
                add(u, v, spacing_m, 35, 0, 0, "residential")
                add(v, u, spacing_m, 35, 0, 0, "residential")

    # One-way diagonal shortcut from N0_0 to N1_1
    add(node_id(0, 0), node_id(1, 1), spacing_m * 1.4, 50, 0, 1, "link")

    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["u", "v", "lat_u", "lon_u", "lat_v", "lon_v", "distance_m", "speed_kph", "toll", "one_way", "road_class"]
        )
        writer.writerows(rows)

    return target


if __name__ == "__main__":
    written = write_grid()
    print(f"roads.csv written to {written}")
