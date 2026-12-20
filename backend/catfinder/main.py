# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Process entry point wiring config -> logging -> DB -> runtime -> app -> uvicorn."""

from __future__ import annotations

import argparse
import asyncio
import logging
import multiprocessing
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

import uvicorn
from pydantic import SecretStr

from catfinder import logging as catlogger
from catfinder import secret_store
from catfinder.app import create_app
from catfinder.config import (
    ENV_CONTACT_EMAIL,
    ENV_HUMAN_LOGS,
    ENV_LOG_LEVEL,
    Config,
    load_config,
    load_user_config,
)
from catfinder.core.event_broker import EventBroker
from catfinder.core.ipc import (
    HandshakeInfo,
    bind_loopback_socket,
    delete_port_json_if_owned,
    generate_token,
    kill_stale_backend,
    runtime_dir,
)
from catfinder.core.operations import Operations
from catfinder.core.runner import RunDispatcher
from catfinder.core.runtime import VITE_ORIGIN, RuntimeContext
from catfinder.db.ddl import migrate
from catfinder.db.models import utc_now
from catfinder.db.session import create_engine, create_sessionmaker

logger = catlogger.get_logger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="catfinder", description="CatFinder backend")
    parser.add_argument("--init-db", action="store_true", help="apply migrations and exit")
    parser.add_argument("--self-check", action="store_true", help="boot, probe /health and exit")
    parser.add_argument("--contact-email", help="contact email override")
    parser.add_argument("--log-level", help="debug|info|warning|error")
    parser.add_argument("--human-logs", action="store_true", help="human-readable log output")
    parser.add_argument(
        "--origin", help="exact allowed web origin (Vite or http://tauri.localhost)"
    )
    return parser


def _parse_level(value: str | None) -> int:
    levels = {
        "debug": logging.DEBUG,
        "info": logging.INFO,
        "warning": logging.WARNING,
        "error": logging.ERROR,
    }
    return levels.get((value or "info").lower(), logging.INFO)


def _env_bool(value: str | None) -> bool:
    return (value or "").lower() in {"1", "true", "yes", "on"}


def _secrets(cfg: Config) -> list[str]:
    secrets = [str(cfg.user.contact_email)]
    if cfg.user.core_api_key is not None:
        secrets.append(cfg.user.core_api_key.get_secret_value())
    if cfg.user.openalex_api_key is not None:
        secrets.append(cfg.user.openalex_api_key.get_secret_value())
    if cfg.user.springer_nature_api_key is not None:
        secrets.append(cfg.user.springer_nature_api_key.get_secret_value())
    return secrets


def _build_runtime(
    port: int,
    db_url: str | None = None,
    *,
    root: Path | None = None,
    config: Config | None = None,
    origin: str = VITE_ORIGIN,
) -> RuntimeContext:
    """Create the engine, session factory and runtime context (token/authority ready)."""
    engine = create_engine(db_url)
    session_factory = create_sessionmaker(engine)
    runtime = RuntimeContext(
        handshake=HandshakeInfo(
            port=port, pid=os.getpid(), token=generate_token(), started_at=utc_now()
        ),
        engine=engine,
        session_factory=session_factory,
        root=root or Path("."),
        config=config,
        operations=Operations(session_factory),
        broker=EventBroker(session_factory),
        origin=origin,
    )
    runtime.dispatcher = RunDispatcher(runtime)
    return runtime


def _run_self_check() -> int:
    """Boot against a temp DB and confirm authenticated GET /health returns 200."""
    from fastapi.testclient import TestClient

    os.environ["CATFINDER_RUNTIME_DIR"] = tempfile.mkdtemp()
    db = Path(tempfile.mkdtemp()) / "selfcheck.db"
    runtime = _build_runtime(49152, f"sqlite+aiosqlite:///{db}")
    app = create_app(runtime)
    token = runtime.handshake.token
    with TestClient(app, base_url="http://127.0.0.1:49152") as client:
        response = client.get("/health", headers={"Authorization": f"Bearer {token}"})
    if response.status_code != 200:
        logger.error("self-check failed: /health returned %s", response.status_code)
        return 1
    logger.info("self-check OK")
    return 0


def _run_init_db() -> int:
    async def _apply() -> None:
        engine = create_engine()
        await migrate(engine)
        await engine.dispose()

    asyncio.run(_apply())
    logger.info("database migrated")
    return 0


def _apply_persisted_settings(cfg: Config, cli: dict[str, object]) -> Config:
    """Merge user settings persisted by PATCH /settings; explicit CLI/env email still wins."""
    path = runtime_dir() / "config.yml"
    if not path.exists():
        return cfg
    try:
        persisted = load_user_config(path)
    except Exception:
        return cfg
    # API keys live in the OS keychain (config.yml is secret-free).
    keys = secret_store.load_api_keys()
    core_key = keys.get("core_api_key")
    if core_key:
        persisted.core_api_key = SecretStr(core_key)
    openalex_key = keys.get("openalex_api_key")
    if openalex_key:
        persisted.openalex_api_key = SecretStr(openalex_key)
    springer_key = keys.get("springer_nature_api_key")
    if springer_key:
        persisted.springer_nature_api_key = SecretStr(springer_key)
    elsevier_key = keys.get("elsevier_api_key")
    if elsevier_key:
        persisted.elsevier_api_key = SecretStr(elsevier_key)
    cli_email = cli.get("contact_email") or os.environ.get(ENV_CONTACT_EMAIL)
    if cli_email:
        persisted.contact_email = cli_email  # type: ignore[assignment]
    return Config(user=persisted, task=cfg.task)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse args, load config, build the runtime and serve on a retained socket."""
    args = _build_parser().parse_args(argv)

    human = args.human_logs or _env_bool(os.environ.get(ENV_HUMAN_LOGS))
    level = _parse_level(args.log_level or os.environ.get(ENV_LOG_LEVEL))
    catlogger.setup_logging(level=level, human=human, log_dir=runtime_dir())
    # Terminate any backend orphaned by an ungraceful previous exit so two
    # backends never race on task.db migrations.
    kill_stale_backend()

    if args.self_check:
        return _run_self_check()

    cli: dict[str, object] = {}
    if args.contact_email:
        cli["contact_email"] = args.contact_email
    cfg = load_config(cli=cli, env=dict(os.environ))
    cfg = _apply_persisted_settings(cfg, cli)
    catlogger.register_secrets(_secrets(cfg))

    if args.init_db:
        return _run_init_db()

    sock = bind_loopback_socket()
    port = int(sock.getsockname()[1])
    root = cfg.user.output_root if cfg.user.output_root is not None else Path.home() / "CatFinder"
    root.mkdir(parents=True, exist_ok=True)
    origin = args.origin or os.environ.get("CATFINDER_ORIGIN") or VITE_ORIGIN
    runtime = _build_runtime(port, root=root, config=cfg, origin=origin)
    app = create_app(runtime)

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="info")
    server = uvicorn.Server(config)
    try:
        asyncio.run(server.serve(sockets=[sock]))
    finally:
        delete_port_json_if_owned(runtime.handshake)
        sock.close()
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
