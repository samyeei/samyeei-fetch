"""Read-only APIBay adapter for movie search."""

import html
import re
from datetime import datetime, timezone
from urllib.parse import quote

import httpx


def _magnet(info_hash, name):
    if not re.fullmatch("[0-9a-fA-F]{40}", info_hash):
        raise ValueError("Invalid hash")
    return f"magnet:?xt=urn:btih:{info_hash}&dn={quote(name, safe='')}"


def get(endpoint, **params):
    res = httpx.get(
        "https://apibay.org/" + endpoint + ".php", params=params, timeout=20
    )
    res.raise_for_status()
    return res.json()


def search_torrents(query, category, limit, min_seeders):
    if category != "video":
        raise ValueError("Unsupported category")
    hits = []
    try:
        for r in get("q", q=query, cat=200):
            seeds = int(r.get("seeders") or 0)
            if seeds < min_seeders or not str(r.get("category", "")).startswith("2"):
                continue
            size = int(r.get("size") or 0)
            hits.append(
                dict(
                    id=str(r["id"]),
                    name=html.unescape(r["name"]),
                    info_hash=r["info_hash"],
                    seeders=seeds,
                    imdb=r.get("imdb"),
                    size=f"{size / 2**30:.2f} GiB",
                    added=str(
                        datetime.fromtimestamp(int(r["added"]), timezone.utc).date()
                    ),
                )
            )
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return {"error": True}
    return {"results": sorted(hits, key=lambda x: -x["seeders"])[:limit]}


def torrent_details(torrent_id):
    meta = get("t", id=torrent_id)
    files = get("f", id=torrent_id)
    items = []
    for f in files:
        name = f["name"]
        if isinstance(name, list):
            name = name[0]
        items.append({"name": html.unescape(name)})
    return {"info_hash": meta["info_hash"], "file_list": items}
