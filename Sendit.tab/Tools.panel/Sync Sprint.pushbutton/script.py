# -*- coding: utf-8 -*-
__title__  = "Sync\nSprint"
__author__ = "Sendit"
__doc__    = """Sync Sprint - practice mode

A rhythm game that drills your Revit keyboard shortcuts. Type each
command's alias before it reaches the hit line; combos multiply your
score and the queue targets the shortcuts you miss most.

It also auto-launches whenever Synchronize with Central starts, so dead
sync time becomes shortcut practice (toggle on the game's start screen).

This button starts a practice run (30 s / 1 min / 3 min / endless)."""

from pyrevit import HOST_APP, forms

from syncsprint import launcher

if not launcher.launch("practice", HOST_APP.version):
    forms.alert("Sync Sprint is already running - look for its window "
                "(it may be behind Revit or minimized).",
                title="Sync Sprint", exitscript=True)
