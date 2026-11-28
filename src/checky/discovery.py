"""The repos of a GitHub org or user, for the members an org file discovers.

``checky org discover`` writes the whole list, unfiltered, to ``$CHECKY_DATA/org-cache/<org>/repos.jsonl``.
Loading the org file only reads that file and applies its filters, so a run needs no network and gives the
same members until the next discovery. Like ``checky fetch``, a failed request leaves the old file in place.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from checky.commands.fetch import ApiError, RateLimited, Transport, pages, write_jsonl
from checky.config import OrgConfig, org_cache_path


def repo_row(item: dict) -> dict[str, Any]:
    return {
        "name": item["name"], "full_name": item.get("full_name") or "", "default_branch": item.get("default_branch"),
        "archived": bool(item.get("archived")), "fork": bool(item.get("fork")), "language": item.get("language"),
        "pushed_at": item.get("pushed_at"), "private": bool(item.get("private")),
    }


def list_repos(transport: Transport, login: str) -> list[dict[str, Any]]:
    """Every repo of the login, by name. The org endpoint answers 404 for a user, so a user is the fallback."""
    try:
        items = [i for page in pages(transport, f"orgs/{login}/repos", {"type": "all"}) for i in page]
    except ApiError as err:
        if err.status != 404:
            raise
        items = [i for page in pages(transport, f"users/{login}/repos", {"type": "owner"}) for i in page]
    rows = {i["name"]: repo_row(i) for i in items}  # a repo created during the walk shifts the pages
    return [rows[name] for name in sorted(rows)]


def refresh_discovery(org: OrgConfig, transport: Transport, say: Callable[[str], None] = print) -> int:
    """Write the cache of the org. Returns 0, or 1 when nothing was written."""
    if not org.github:
        say(f"{org.name}: the org file has no 'github' login, nothing to discover")
        return 1
    try:
        rows = list_repos(transport, org.github)
    except (RateLimited, ApiError) as err:
        say(f"{org.name}: discovery of {org.github} stopped ({err}), the list of repos was not changed")
        return 1
    path = org_cache_path(org.name)
    write_jsonl(path, rows)
    say(f"{org.name}: {len(rows)} repos of {org.github} via {transport.name} into {path}")
    return 0
