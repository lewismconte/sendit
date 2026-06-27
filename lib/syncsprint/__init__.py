# -*- coding: utf-8 -*-
"""Sync Sprint -- a Revit keyboard-shortcut rhythm game for pyRevit.

Modules:
    data     -- shortcut map loading (live KeyboardShortcuts.xml or defaults),
                stats persistence (pure file I/O, no Revit API)
    launcher -- cross-thread sync-state flags + STA game-thread spawning
    engine   -- the WPF game itself (runs on its own thread + Dispatcher,
                makes ZERO Revit API calls)
"""
