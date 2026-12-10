#!/usr/bin/env python3
"""history / heads / upgrade without importing app models.

``aerich migrate`` stays on the official Aerich CLI (it needs every model and the
content snapshot). This script only opens the app database and the ``aerich`` table.
history, heads, and a no-op upgrade select ``version`` only. A non-empty upgrade
copies ``content`` from the previous latest row and does not call
``get_models_describe``.

Mirrors Aerich 0.7.1:

- ``Migrate.get_all_version_files`` in ``aerich/migrate.py``
- ``Command.history`` / ``Command.heads`` / ``Command.upgrade`` in ``aerich/__init__.py``
- stdout lines from ``aerich/cli.py`` (plain text, no color)

Run from ``riveredge-backend``:

    uv run python scripts/aerich_fast.py history
    uv run python scripts/aerich_fast.py heads
    uv run python scripts/aerich_fast.py upgrade
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "models"
MIGRATIONS_DIR = BACKEND_ROOT / "migrations" / APP_NAME


def get_all_version_files(migrate_location: Path) -> list[str]:
    """Same listing and sort as Aerich 0.7.1 ``Migrate.get_all_version_files``.

    ``os.listdir`` plus ``int`` before the first underscore. Does not import modules.
    """
    return sorted(
        filter(lambda name: name.endswith("py"), os.listdir(migrate_location)),
        key=lambda name: int(name.split("_")[0]),
    )


def _prepare_import_path() -> None:
    os.chdir(BACKEND_ROOT)
    src = str(BACKEND_ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)


def _tortoise_config() -> dict:
    """Connection fields from ``infra_settings``, same source as ``database.py``.

    Registers only ``aerich.models``. Does not import ``database.py`` (that module
    lists every app model for the official aerich CLI).
    """
    from infra.config.infra_config import infra_settings as settings
    from infra.config.infra_config import setup_tortoise_timezone_env

    setup_tortoise_timezone_env()
    host = "127.0.0.1" if settings.DB_HOST == "localhost" else settings.DB_HOST
    return {
        "connections": {
            "default": {
                "engine": "tortoise.backends.asyncpg",
                "credentials": {
                    "host": host,
                    "port": settings.DB_PORT,
                    "user": settings.DB_USER,
                    "password": settings.DB_PASSWORD,
                    "database": settings.DB_NAME,
                    "min_size": 1,
                    "max_size": 2,
                    "max_queries": 50000,
                    "max_inactive_connection_lifetime": 60.0,
                    "command_timeout": 300,
                    "server_settings": {
                        "application_name": "riveredge_aerich_fast",
                        "timezone": settings.TIMEZONE,
                        "tcp_user_timeout": "30000",
                        "idle_in_transaction_session_timeout": "60000",
                    },
                },
            }
        },
        "routers": [],
        "apps": {
            APP_NAME: {
                "models": ["aerich.models"],
                "default_connection": "default",
            }
        },
        "use_tz": settings.USE_TZ,
        "timezone": settings.TIMEZONE,
    }


async def _applied_versions_newest_first() -> list[str]:
    """One query: ``version`` for app ``models``, ordered by id descending.

    Does not select ``content``.
    """
    from aerich.models import Aerich

    rows = await Aerich.filter(app=APP_NAME).order_by("-id").values_list(
        "version", flat=True
    )
    return list(rows)


async def _previous_snapshot_content() -> dict:
    """Latest ``aerich.content`` for app ``models``.

    Called only when the pending file list is non-empty. Selects ``content``
    of the newest row (``-id``). Does not call ``get_models_describe``.
    """
    from aerich.models import Aerich

    rows = await (
        Aerich.filter(app=APP_NAME)
        .order_by("-id")
        .limit(1)
        .values_list("content", flat=True)
    )
    if not rows:
        raise SystemExit(
            "aerich_fast upgrade: no previous aerich row to copy content from; "
            "refusing to execute migration SQL"
        )
    content = rows[0]
    if isinstance(content, (str, bytes)):
        content = Aerich._meta.fields_map["content"].to_python_value(content)
    if not isinstance(content, dict) or len(content) == 0:
        raise SystemExit(
            "aerich_fast upgrade: previous aerich content is empty; "
            "refusing to write an empty snapshot"
        )
    return content


async def _upgrade_pending(pending: list[str]) -> None:
    """Apply each missing file the way ``Command.upgrade`` does.

    Source: ``aerich/__init__.py`` ``Command.upgrade``. Each file is its own
    ``in_transaction``. ``Aerich.create`` writes ``version``, ``app``, and
    ``content`` copied from the previous latest row. A failure leaves the
    transaction and is not recorded. Later files are not attempted.
    """
    from aerich.models import Aerich
    from aerich.utils import import_py_file
    from tortoise.transactions import in_transaction

    content = await _previous_snapshot_content()
    for version_file in pending:
        async with in_transaction("default") as conn:
            module = import_py_file(MIGRATIONS_DIR / version_file)
            upgrade = getattr(module, "upgrade")
            await conn.execute_script(await upgrade(conn))
            await Aerich.create(
                version=version_file,
                app=APP_NAME,
                content=content,
            )
        print(f"Success upgrade {version_file}")


async def run(command: str) -> None:
    from tortoise import Tortoise

    started = time.perf_counter()
    await Tortoise.init(config=_tortoise_config())
    try:
        files = get_all_version_files(MIGRATIONS_DIR)
        applied_newest_first = await _applied_versions_newest_first()
        applied = set(applied_newest_first)
        pending = [name for name in files if name not in applied]
        latest = applied_newest_first[0] if applied_newest_first else ""

        if command == "history":
            if not files:
                print("No history, try migrate")
            else:
                for name in files:
                    print(name)
        elif command == "heads":
            if not pending:
                print("No pending migrations")
            else:
                for name in pending:
                    print(name)
        elif command == "upgrade":
            if not pending:
                print("No upgrade items found")
            else:
                await _upgrade_pending(pending)
        else:
            raise SystemExit(f"unknown command {command}")

        elapsed = time.perf_counter() - started
        print(
            f"files={len(files)} applied={len(applied)} pending={len(pending)} "
            f"latest={latest} elapsed_s={elapsed:.3f}",
            file=sys.stderr,
        )
    finally:
        await Tortoise.close_connections()


def main(argv: list[str] | None = None) -> None:
    _prepare_import_path()
    parser = argparse.ArgumentParser(
        description="Fast aerich history, heads, and upgrade (not migrate)."
    )
    parser.add_argument("command", choices=("history", "heads", "upgrade"))
    args = parser.parse_args(argv)
    asyncio.run(run(args.command))


if __name__ == "__main__":
    main()
