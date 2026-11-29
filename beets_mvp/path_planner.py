"""Calculate Beets paths in an isolated plugin process and disposable catalog.

The catalog snapshot gives album-only fields and aunique the same context as a
real import, without registering Inbox files or changing the managed catalog.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


def _encode(value):
    if isinstance(value, bytes):
        return {"__bytes__": base64.b64encode(value).decode("ascii")}
    raise TypeError(type(value).__name__)


def _decode(value):
    if set(value) == {"__bytes__"}:
        return base64.b64decode(value["__bytes__"])
    return value


def destinations(app, items, *, album=None, importing=False):
    """Return paths for a complete batch, using its proposed album metadata."""
    items = list(items)
    if not items:
        return []
    payload = {
        "config": app.config["BEETS_CONFIG"], "database": app.config["BEETS_DB"],
        "directory": app.config["LIBRARY_PATH"], "importing": importing,
        "items": [dict(item) for item in items],
        "album": dict(album) if album is not None else None,
    }
    try:
        result = subprocess.run(
            [sys.executable, "-m", "beets_mvp.path_planner"],
            input=json.dumps(payload, default=_encode), text=True,
            capture_output=True, timeout=60, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Beets path planning timed out; no files were changed.") from exc
    if result.returncode:
        # Avoid returning plugin output, which can contain configuration secrets.
        raise ValueError("Beets could not evaluate the configured paths. Check enabled plugins and inline fields; no files were changed.")
    try:
        paths = json.loads(result.stdout)
        if not isinstance(paths, list) or len(paths) != len(items) or any(not isinstance(p, str) for p in paths):
            raise ValueError("Invalid Beets path result")
    except (ValueError, TypeError) as exc:
        raise ValueError("Beets path planning returned an invalid result; no files were changed.") from exc
    return [Path(path) for path in paths]


def _plan(payload):
    from beets import config, plugins
    from beets.library import Item, Library

    config.clear()
    # LazyConfig buffers set_file before its first read; load defaults first so
    # the explicit installation file is applied on a fresh process as well.
    config.read(user=False, defaults=True)
    config.set_file(payload["config"])
    config.read(user=False, defaults=False)
    with tempfile.TemporaryDirectory(prefix="cratekeep-paths-") as temporary:
        database = str(Path(temporary) / "library.db")
        # SQLite backup includes committed WAL contents and avoids copying a live
        # database file inconsistently. Only the disposable snapshot is mutated.
        with sqlite3.connect(payload["database"]) as source, sqlite3.connect(database) as target:
            source.backup(target)
        config["library"] = database
        config["directory"] = payload["directory"]
        plugins.load_plugins()
        loaded = list(plugins.find_plugins())
        if set(plugins.get_plugin_names()) - {plugin.name for plugin in loaded}:
            raise ValueError("A configured Beets plugin could not be loaded")
        fields = set().union(*(set(p.template_fields) | set(p.album_template_fields) for p in loaded))
        for section in ("item_fields", "album_fields"):
            if config[section].exists() and set(config[section].get()) - fields:
                raise ValueError("An inline template field could not be compiled")
        library = Library(database, directory=payload["directory"])
        # Snapshot writes are preview bookkeeping, not real catalog changes.
        # Keep notification hooks out of this isolated process after plugin
        # initialization; template fields/functions remain available.
        plugins.send = lambda *args, **kwargs: None
        if payload["importing"]:
            items = [Item(**{k: v for k, v in row.items() if k not in {"id", "album_id"}})
                     for row in payload["items"]]
            library.add_album(items)
            # FtInTitle runs as an import stage even for As Is imports. Mirror
            # its metadata-only transformation before formatting filenames;
            # other import stages (art fetching, writes) do not belong in preview.
            for plugin in loaded:
                if plugin.name == "ftintitle" and plugin.auto:
                    for item in items:
                        if plugin.ft_in_title(item, item.get("albumartist") or ""):
                            item.store()
        else:
            if payload["album"] is not None:
                row = payload["album"]
                album = library.get_album(row["id"])
                album.update(row)
                album.store()
            items = []
            for row in payload["items"]:
                item = library.get_item(row["id"])
                item.update(row)
                item.store()
                items.append(item)
        # Disambiguators and album-scoped fields now see the proposed records.
        return [os.fsdecode(item.destination()) for item in items]


if __name__ == "__main__":
    payload = json.load(sys.stdin, object_hook=_decode)
    paths = _plan(payload)
    print(json.dumps(paths))
