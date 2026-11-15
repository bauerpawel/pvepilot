"""Process entrypoint. Configuration comes from the environment, never from argv."""

from __future__ import annotations

import os
import sys

import anyio

from pvepilot.config import ConfigError, load_settings
from pvepilot.log import configure_logging, log_configuration, logger
from pvepilot.proxmox import StartupError, build_runtimes, startup_check
from pvepilot.server import create_server, serve


def main() -> None:
    try:
        settings = load_settings(os.environ)
    except ConfigError as exc:
        for problem in exc.problems:
            print(f"pvepilot: {problem}", file=sys.stderr)
        raise SystemExit(1) from None

    configure_logging(settings)
    log_configuration(settings)
    runtimes = build_runtimes(settings)
    try:
        anyio.run(startup_check, settings, runtimes)
    except StartupError as exc:
        logger.error("%s", exc)
        raise SystemExit(1) from None

    serve(create_server(settings, runtimes), settings)
