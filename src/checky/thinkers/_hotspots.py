"""Select file scores at or above a percentile of the whole metric table."""

from math import floor


def top_hotspot_paths(rows: dict[str, float], percentile: float) -> set[str]:
    if not rows:
        return set()
    values = sorted(rows.values())
    position = min(1.0, max(0.0, percentile)) * (len(values) - 1)
    lower = floor(position)
    fraction = position - lower
    threshold = values[lower]
    if fraction:
        threshold += fraction * (values[lower + 1] - threshold)
    return {path for path, score in rows.items() if score >= threshold}
