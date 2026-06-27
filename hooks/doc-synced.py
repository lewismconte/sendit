# -*- coding: utf-8 -*-
"""pyRevit hook: DocumentSynchronizedWithCentral.

Fires when the sync completes (success OR failure). Only sets a process-
wide flag -- the game's own render loop notices it and ends the run, so
nothing here ever blocks Revit or touches the game thread directly.
"""
import os
import sys

_lib = os.path.join(os.path.dirname(os.path.dirname(__file__)), "lib")
if _lib not in sys.path:
    sys.path.append(_lib)

try:
    from syncsprint import launcher
    launcher.on_sync_ended()
except Exception:
    try:
        import traceback
        _dir = os.path.join(os.environ.get("APPDATA", "."), "SyncSprint")
        if not os.path.isdir(_dir):
            os.makedirs(_dir)
        with open(os.path.join(_dir, "hooks.log"), "a") as _f:
            _f.write("doc-synced hook FAILED:\n" +
                     traceback.format_exc() + "\n")
    except Exception:
        pass
