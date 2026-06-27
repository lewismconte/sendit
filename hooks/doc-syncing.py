# -*- coding: utf-8 -*-
"""pyRevit hook: DocumentSynchronizingWithCentral.

Runs on Revit's main thread the instant a sync begins -- the sync is
waiting on us, so this only flags the sync state and (if enabled) spawns
the game on its own STA thread, then returns immediately.
"""
import os
import sys

_lib = os.path.join(os.path.dirname(os.path.dirname(__file__)), "lib")
if _lib not in sys.path:
    sys.path.append(_lib)

try:
    try:
        from pyrevit import HOST_APP
        _version = HOST_APP.version
    except Exception:
        _version = None
    from syncsprint import launcher
    launcher.on_sync_started(_version)
except Exception:
    # a broken game must never break a sync -- but log it so it's findable
    try:
        import traceback
        _dir = os.path.join(os.environ.get("APPDATA", "."), "SyncSprint")
        if not os.path.isdir(_dir):
            os.makedirs(_dir)
        with open(os.path.join(_dir, "hooks.log"), "a") as _f:
            _f.write("doc-syncing hook FAILED:\n" +
                     traceback.format_exc() + "\n")
    except Exception:
        pass
