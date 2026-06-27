# -*- coding: utf-8 -*-
"""Game-thread spawning and sync-state signalling for Sync Sprint.

Threading model (THE critical constraint):

- Revit's main UI thread is blocked during Synchronize with Central, so the
  game window runs on its OWN STA thread with its own WPF Dispatcher
  (engine.run_game calls Dispatcher.Run).
- Hooks run on Revit's thread and must return instantly: they only write
  small string flags into AppDomain data (process-wide, shared across all
  pyRevit script engines) and optionally spawn the game thread.
- The game POLLS those flags on its render tick. No cross-thread delegate
  marshalling, no Revit API calls after launch -- the game is pure .NET/WPF
  while the sync runs.

Every decision is breadcrumbed to %APPDATA%/SyncSprint/hooks.log so a sync
that doesn't launch the game is diagnosable after the fact.
"""

import os
import time
import traceback

from System import AppDomain, Environment
from System.Threading import Thread, ThreadStart, ApartmentState

# AppDomain data keys (string values only -- safe across script engines)
K_STATE = "SYNCSPRINT_SYNC_STATE"          # "syncing" | "done"
K_SEQ = "SYNCSPRINT_SYNC_SEQ"              # str(int), bumped per sync start
K_DONE_SEQ = "SYNCSPRINT_DONE_SEQ"         # seq of the last finished sync
K_HEARTBEAT = "SYNCSPRINT_HEARTBEAT"       # str(Environment.TickCount)

HEARTBEAT_FRESH_MS = 5000


def _set(key, value):
    AppDomain.CurrentDomain.SetData(key, value)


def _get(key):
    return AppDomain.CurrentDomain.GetData(key)


def log(msg):
    """Append a breadcrumb to hooks.log. Never raises."""
    try:
        from syncsprint import data
        path = os.path.join(data.app_data_dir(), "hooks.log")
        with open(path, "a") as f:
            f.write("{0}  {1}\n".format(
                time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def heartbeat():
    """Called by the game every frame so launchers can detect a live game."""
    _set(K_HEARTBEAT, str(Environment.TickCount))


def game_running():
    raw = _get(K_HEARTBEAT)
    try:
        last = int(raw)
    except (TypeError, ValueError):
        return False
    return abs(Environment.TickCount - last) < HEARTBEAT_FRESH_MS


def current_seq():
    raw = _get(K_SEQ)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def done_seq():
    raw = _get(K_DONE_SEQ)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return -1


def launch(mode, revit_version=None):
    """Spawn the game window on its own STA thread.

    All data the game needs (shortcut map, stats) is read HERE, before the
    thread starts -- the game itself never touches Revit or pyRevit.

    Args:
        mode: "sync" (run until the sync-finished flag) or "practice"
        revit_version: host version string for locating KeyboardShortcuts.xml

    Returns:
        bool: False if a game window is already live.
    """
    if game_running():
        log("launch({0}): skipped, game already running".format(mode))
        return False

    from syncsprint import data
    pool, source = data.load_shortcut_pool(revit_version)
    stats = data.load_stats()
    cfg = {
        "mode": mode,
        "pool": pool,
        "source": source,
        "stats": stats,
        "sync_seq": current_seq(),
    }

    # Import the engine NOW, on this thread: pyRevit may recycle the hook
    # script engine the moment the hook returns, so module imports must not
    # still be racing on the game thread when that happens.
    from syncsprint import engine

    # mark alive immediately so a double-fire can't spawn two windows
    heartbeat()

    def _thread_main():
        try:
            engine.run_game(cfg)
        except Exception:
            log("game thread CRASHED:\n" + traceback.format_exc())

    t = Thread(ThreadStart(_thread_main))
    t.SetApartmentState(ApartmentState.STA)   # mandatory for WPF
    t.IsBackground = True                     # never outlive Revit
    t.Name = "SyncSprintGame"
    t.Start()
    log("launch({0}): game thread started ({1} shortcuts from {2})".format(
        mode, len(pool), source))
    return True


def on_sync_started(revit_version=None):
    """doc-syncing hook entry. Must return fast -- sync is waiting on us."""
    _set(K_SEQ, str(current_seq() + 1))
    _set(K_STATE, "syncing")
    log("doc-syncing fired (seq {0}, revit {1})".format(
        current_seq(), revit_version))
    from syncsprint import data
    if data.load_stats()["settings"].get("auto_launch", True):
        launch("sync", revit_version)
    else:
        log("auto-launch disabled in settings, not launching")


def on_sync_ended():
    """doc-synced hook entry. Flag only -- the game's tick loop reacts."""
    _set(K_DONE_SEQ, str(current_seq()))
    _set(K_STATE, "done")
    log("doc-synced fired (seq {0})".format(current_seq()))
