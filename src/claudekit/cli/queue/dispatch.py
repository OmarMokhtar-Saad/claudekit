"""``ck queue dispatch``: one dispatcher tick (Air daemon) or a read-only ``--dry-run`` plan."""
from __future__ import annotations

import fcntl
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Optional

from claudekit.cli.queue.dispatch_exec import run_env
from claudekit.cli.queue.quarantine import LIST_PATH
from claudekit.queue import batch_window, forge_fixture, quarantine
from claudekit.queue import config as queue_config
from claudekit.queue import dispatch_config as dc
from claudekit.queue.dispatch import Deps, Dispatcher
from claudekit.queue.dispatch_ports import ForgeError, scrub_env
from claudekit.queue.dry_run import DryRun, DryRunDeps
from claudekit.queue.dry_run_store import DryRunStore, make_handler
from claudekit.queue.github_surface import GhApi, GithubSurface
from claudekit.queue.grants import GrantLog
from claudekit.queue.handlers import build_handlers
from claudekit.queue.inbox import Inbox
from claudekit.queue.quarantine_journal import QuarantineJournal
from claudekit.queue.quarantine_pro import QuarantinePro
from claudekit.queue.reaper_git import GitReaper
from claudekit.queue.store import Store, StoreError
from claudekit.security.entropy import load_allow_paths


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


def _read_token(path: Optional[Path]) -> Optional[str]:
    if path is None:
        return None
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except OSError as exc:
        raise dc.DispatchConfigError(f"bot token unreadable: {type(exc).__name__}") from exc


def _git_for(cfg: dc.DispatchConfig, env: Dict[str, str]) -> Callable[[str], Any]:
    from claudekit.queue.staging_git import GitStaging

    return lambda repo: GitStaging(cfg.repos[repo].clone, run_env, env)


def _deps(cfg: dc.DispatchConfig, inbox_dir: Path, store: Store,
          forge: Any, env: Dict[str, str], pro: Any, oracle: Any = None,
          lander: Any = None, dry_run: bool = False) -> Deps:
    def render_board() -> None:
        from claudekit.queue.board import render, write_atomic

        write_atomic(cfg.board_path(), render([(r, store.load(r)) for r in store.repos()], _now()))

    inbox = Inbox(inbox_dir, _now, _uuid)
    github = (GithubSurface(GhApi(run_env, env, dry_run=dry_run), cfg.state_dir / "github",
                            cfg.github_owner_logins, lambda p: inbox.drop("grant", p))
              if dry_run or cfg.bot_token_path else None)  # no bot token = no GitHub surface
    runs = DryRunStore(cfg.state_dir / "dry-run")
    deps = Deps(cfg, store, inbox, forge, _git_for(cfg, env), pro,
                _now, _uuid, render_board=render_board,
                allow_paths=lambda repo: load_allow_paths(cfg.repos[repo].clone),
                reaper_for=lambda repo: GitReaper(cfg.repos[repo].clone, run_env, env),
                oracle=oracle, lander=lander, github=github,
                handlers=build_handlers(GrantLog(cfg.state_dir / "grants.log", _now),
                                        make_handler(runs, cfg.repos)))
    if not dry_run:  # the --dry-run plan path never starts a PR dry run
        if cfg.lookahead:
            from claudekit.queue.forge_ci import GhCi
            from claudekit.queue.lookahead import Lookahead

            deps.lookahead = Lookahead(GhCi(run_env, env))
        deps.dry_run = DryRun(DryRunDeps(
            cfg, store, runs, forge, deps.git_for, pro, _now, _uuid,
            allow_paths=deps.allow_paths, reaper_for=deps.reaper_for,
            api=github.api if github else None, oracle=oracle))
    return deps


def _dry_run_dispatcher(store: Store, root: Path, config: Optional[str]) -> Dispatcher:
    env = scrub_env()
    raw = forge_fixture.read(root)
    if raw is None:
        cfg = dc.load(Path(config) if config else None)
        from claudekit.queue.forge_gh import GhForge

        forge: Any = GhForge(run_env, scrub_env(_read_token(cfg.bot_token_path)))
    else:
        cfg = dc.from_fixture(raw, root)
        clone = raw.get("clone")
        if not isinstance(clone, str) or not clone:
            raise dc.DispatchConfigError("fixture needs a clone path")
        cfg = _with_clone(cfg, store, root / clone)
        forge = forge_fixture.FixtureForge(raw)
    return Dispatcher(_deps(cfg, root.parent / "inbox", store, forge, env, None, dry_run=True))


def _with_clone(cfg: dc.DispatchConfig, store: Store, clone: Path) -> dc.DispatchConfig:
    from dataclasses import replace

    repos = {r: dc.RepoCfg(r, clone) for r in store.repos()}
    return replace(cfg, repos=repos)


def _dry_run(args) -> int:
    root = Path(args.root) if args.root else queue_config.load(
        Path(args.config) if args.config else None).state_dir
    store = Store(root, _now)
    repos = [args.repo] if args.repo else store.repos()
    if len(repos) != 1:
        print("queue dispatch --dry-run: pass --repo (need exactly one repo)", file=sys.stderr)
        return 2
    disp = _dry_run_dispatcher(store, root, args.config)
    print(json.dumps(disp.plan(repos[0]), indent=2, sort_keys=True))
    return 0


def _oracle(cfg: dc.DispatchConfig, store: Store, pro: Any, env: Dict[str, str]) -> Any:
    from claudekit.queue import actions_health
    from claudekit.queue.forge_ci import GhCi
    from claudekit.queue.oracle import Oracle
    from claudekit.queue.oracle_deps import OracleDeps
    from claudekit.queue.oracle_git import OracleGit
    from claudekit.queue.oracle_store import OracleStore

    return Oracle(OracleDeps(
        store, OracleStore(cfg.state_dir / "oracle"), pro,
        lambda repo: OracleGit(cfg.repos[repo].clone, run_env, env),
        lambda repo: GitReaper(cfg.repos[repo].clone, run_env, env),
        GhCi(run_env, env), _now, cfg.heartbeat_s, batch_window.cap_fn(cfg, store),
        enabled=bool(cfg.oracle), unreachable_cap_s=cfg.unreachable_cap_s,
        actions_down=actions_health.probe()))


def _lander(cfg: dc.DispatchConfig, store: Store, forge: Any, env: Dict[str, str]) -> Any:
    """The lander, only when ``dispatch.land`` is 1; the push token never comes from ``env``."""
    if cfg.land != 1 or cfg.app_credentials_path is None:
        return None
    from claudekit.queue.app_token import AppTokens
    from claudekit.queue.app_token_io import openssl_sign, urllib_http
    from claudekit.queue.land import LandDeps, Lander
    from claudekit.queue.land_git import LandGit
    from claudekit.queue.oracle_store import OracleStore

    tokens = AppTokens(cfg.app_credentials_path, openssl_sign(run_env), urllib_http,
                       lambda: _now().timestamp())
    return Lander(LandDeps(store, OracleStore(cfg.state_dir / "oracle"), forge,
                           lambda repo: LandGit(cfg.repos[repo].clone, run_env, env), tokens,
                           _now, cfg.state_dir / "land"))


def _active_list(state_dir: Path, repo: str, path: Path,
                 journal: QuarantineJournal) -> FrozenSet[str]:
    """Load and journal a repo's list under ``.dispatch.lock``; empty when not trustworthy."""
    state_dir.mkdir(parents=True, exist_ok=True)
    fd = os.open(state_dir / ".dispatch.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return frozenset()  # another tick holds it: waive nothing unrecorded
        listing = quarantine.load(path, repo, _now().date())
        if not journal.note_listing(repo, listing):
            print(f"quarantine: {repo} journal write failed, list ignored this tick")
            return frozenset()
    finally:
        os.close(fd)
    if listing.error is not None:
        print(f"quarantine: {listing.error}")
    elif listing.active:
        print(f"quarantine: {len(listing.active)} active")
    return listing.active


def _tick(args, list_path: Optional[Path] = None) -> int:
    path = Path(args.config) if args.config else None
    cfg = dc.load(path)
    qcfg = queue_config.load(path)
    if cfg.pro_host is None or cfg.pro_key is None:
        raise dc.DispatchConfigError("dispatch.pro_host and dispatch.pro_key are required")
    env = scrub_env(_read_token(cfg.bot_token_path))
    from claudekit.queue.forge_gh import GhForge
    from claudekit.queue.pro_client import ProClient

    store = Store(cfg.state_dir, _now)
    pro = ProClient(run_env, cfg.pro_host, cfg.pro_key, scrub_env(), cfg.pro_user)
    forge = GhForge(run_env, env)
    lander = _lander(cfg, store, forge, env)
    listed = list_path or Path(os.path.expanduser(LIST_PATH))
    journal = QuarantineJournal(cfg.state_dir / "quarantine.log", _now)
    for repo in sorted(cfg.repos):
        if args.repo and args.repo != repo:
            continue
        active = _active_list(cfg.state_dir, repo, listed, journal)
        wrapped = QuarantinePro(pro, repo, active, journal)
        disp = Dispatcher(_deps(cfg, qcfg.inbox_dir, store, forge, env, wrapped,
                                _oracle(cfg, store, wrapped, env), lander))
        report = disp.tick(repo)
        print(f"{repo}: {report.status} outcome={report.outcome} promoted={report.promoted}")
    return 0


def run(args) -> int:
    try:
        return _dry_run(args) if args.dry_run else _tick(args)
    except (dc.DispatchConfigError, queue_config.ConfigError, StoreError, ForgeError) as exc:
        print(f"queue dispatch: {exc}", file=sys.stderr)
        return 2
