"""Owner side delivery of a grant: pick the transport for this machine, validate, send."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from claudekit.queue import grants, transport
from claudekit.queue.config import Config
from claudekit.queue.inbox import Inbox

SEND_TIMEOUT_S = 8.0
CONNECT_TIMEOUT_S = 5


class SendError(Exception):
    pass


def make_sender(cfg: Config, run: transport.Run, clock: Callable[[], datetime],
                uuid_factory: Callable[[], Any], remote_ck: str = "ck") -> transport.Transport:
    try:
        if cfg.role == "air":
            if not cfg.state_dir.is_dir():
                raise SendError(
                    f"no queue state at {cfg.state_dir}: this is not the dispatcher host")
            return transport.LocalDrop(Inbox(cfg.inbox_dir, clock, uuid_factory), kind="grant")
        if not cfg.air_host:
            raise SendError("air_host is not set in the queue config")
        return transport.SshEnqueue(run, cfg.air_host, remote_ck, timeout=SEND_TIMEOUT_S,
                                    command="grant", connect_timeout=CONNECT_TIMEOUT_S)
    except (transport.TransportError, ValueError) as exc:
        raise SendError(str(exc)) from exc


def submit(cfg: Config, payload: dict, sender: transport.Transport) -> str:
    """Validate the grant, check the repo allow-list, then hand it to the sender."""
    try:
        fields = grants.validate(payload)
        if fields["repo"] not in cfg.trunk:
            raise ValueError("repo: not a configured repo")
        return sender.send(fields)
    except (transport.TransportError, ValueError) as exc:
        raise SendError(str(exc)) from exc
