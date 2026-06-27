# -*- coding: utf-8 -*-
__title__ = "Reload"
__doc__   = """Version = 1.0
_____________________________________________________________________
Description:
Reloads pyRevit and rebuilds the Sendit toolbar without restarting
Revit. Use this after adding a new button or editing a script so the
changes show up in the ribbon.
_____________________________________________________________________
Author: YOUR NAME"""

# IMPORTS
# ==================================================
from pyrevit import script
from pyrevit.loader import sessionmgr

logger = script.get_logger()

# RELOAD
# ==================================================
# reload_pyrevit() is the call the built-in pyRevit Reload button uses.
# Older builds expose load_session() instead - fall back to it just in case.
try:
    sessionmgr.reload_pyrevit()
except AttributeError:
    from pyrevit.loader.sessionmgr import load_session
    load_session()
except Exception as err:
    logger.error('Reload failed: {}'.format(err))
