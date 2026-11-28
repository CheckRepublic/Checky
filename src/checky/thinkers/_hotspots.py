"""What the hotspot detectors share: the cut of the hotspot table, and the size of a file as a hotspot
states it.

The second factor of a hotspot is ``file.complexity``: the functions of the file plus its decision points.
That number follows the lines of the file (correlation 0.90 to 0.95 on three repositories), so a hotspot
text names it for what it is and shows what a developer can check in the file: its non-blank lines, its
functions and the complexity of its most complex function, which is 1 plus the decision points of that
function (docs/adr/0312).
"""

from math import floor
from typing import Any

from checky.thinkers._stats import count


def top_hotspot_paths(rows: dict[str, float], percentile: float) -> set[str]:
    """The paths whose score is at or above a percentile of the whole metric table."""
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


def size_measures(info: dict[str, Any]) -> dict[str, int]:
    """The size of a file as measures of a hotspot, from its entry in code.symbols.

    ``non_blank_lines`` counts every line that is not blank, comments too. ``highest_function_complexity`` is
    left out for a file without functions. Empty when the symbol table has no entry for the file.
    """
    if "loc" not in info:
        return {}
    functions = info.get("functions", [])
    measures = {"non_blank_lines": info["loc"], "functions": len(functions)}
    if functions:
        measures["highest_function_complexity"] = max(f["complexity"] for f in functions)
    return measures


def size_text(size: dict[str, int]) -> str:
    """ "804 non-blank lines, 108 functions, the most complex has complexity 8", from ``size_measures``."""
    functions, highest = size["functions"], size.get("highest_function_complexity")
    text = f"{count(size['non_blank_lines'], 'non-blank line')}, {count(functions, 'function')}"
    if functions == 1:
        return f"{text} with complexity {highest}"
    return f"{text}, the most complex has complexity {highest}" if functions else text
