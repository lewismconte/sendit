# -*- coding: utf-8 -*-
"""Shortcut map + stats persistence for Sync Sprint.

Everything here is plain file I/O and XML parsing -- safe to call from any
thread, never touches the Revit API. The live KeyboardShortcuts.xml is the
source of truth; DEFAULT_SHORTCUTS is the fallback seed.
"""

import os
import re
import json

# One obvious, editable fallback list: (alias, command, category).
# Revit defaults vary by version/locale -- the live KeyboardShortcuts.xml
# read below is the source of truth.
DEFAULT_SHORTCUTS = [
    ("WA", "Wall",                          "Architecture"),
    ("DR", "Door",                          "Architecture"),
    ("WN", "Window",                        "Architecture"),
    ("CM", "Place a Component",             "Architecture"),
    ("RM", "Room",                          "Architecture"),
    ("RT", "Tag Room",                      "Annotate"),
    ("LL", "Level",                         "Datum"),
    ("GR", "Grid",                          "Datum"),
    ("TX", "Text",                          "Annotate"),
    ("DI", "Aligned Dimension",             "Annotate"),
    ("DL", "Detail Line",                   "Annotate"),
    ("TG", "Tag by Category",               "Annotate"),
    ("CO", "Copy",                          "Modify"),
    ("MV", "Move",                          "Modify"),
    ("RO", "Rotate",                        "Modify"),
    ("AR", "Array",                         "Modify"),
    ("MM", "Mirror - Pick Axis",            "Modify"),
    ("AL", "Align",                         "Modify"),
    ("SL", "Split Element",                 "Modify"),
    ("TR", "Trim/Extend",                   "Modify"),
    ("OF", "Offset",                        "Modify"),
    ("PN", "Pin",                           "Modify"),
    ("MA", "Match Type Properties",         "Modify"),
    ("LW", "Linework",                      "Modify"),
    ("PT", "Paint",                         "Modify"),
    ("RE", "Scale",                         "Modify"),
    ("DE", "Delete",                        "Modify"),
    ("GP", "Create Group",                  "Modify"),
    ("VG", "Visibility/Graphics",           "View"),
    ("VV", "Visibility/Graphics (alt)",     "View"),
    ("TL", "Thin Lines",                    "View"),
    ("WF", "Wireframe",                     "View"),
    ("HL", "Hidden Line",                   "View"),
    ("HH", "Hide Element (temporary)",      "View"),
    ("HC", "Hide Category (temporary)",     "View"),
    ("HI", "Isolate Element (temporary)",   "View"),
    ("HR", "Reset Temporary Hide/Isolate",  "View"),
    ("EH", "Hide Elements",                 "View"),
    ("WT", "Tile Windows",                  "Window"),
    ("ZR", "Zoom in Region",                "Navigation"),
    ("ZO", "Zoom Out (2x)",                 "Navigation"),
    ("ZF", "Zoom to Fit",                   "Navigation"),
]

ALIAS_RE = re.compile(r"^[A-Za-z0-9]{2,4}$")
MAX_POOL = 120


def app_data_dir():
    folder = os.path.join(os.environ.get("APPDATA", "."), "SyncSprint")
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except Exception:
            pass
    return folder


def stats_path():
    return os.path.join(app_data_dir(), "stats.json")


def default_stats():
    return {
        "high_score": 0,
        "runs": 0,
        "aliases": {},   # alias -> {"hit": n, "miss": n}
        "settings": {"auto_launch": True, "muted": False},
    }


def load_stats():
    stats = default_stats()
    try:
        with open(stats_path(), "r") as f:
            saved = json.load(f)
        for key in ("high_score", "runs", "aliases"):
            if key in saved:
                stats[key] = saved[key]
        if isinstance(saved.get("settings"), dict):
            stats["settings"].update(saved["settings"])
    except Exception:
        pass
    return stats


def save_stats(stats):
    try:
        with open(stats_path(), "w") as f:
            json.dump(stats, f, indent=1)
    except Exception:
        pass


def default_pool():
    return [{"alias": a, "command": c, "category": g}
            for (a, c, g) in DEFAULT_SHORTCUTS]


def shortcut_file_candidates(revit_version=None):
    """Possible KeyboardShortcuts.xml paths, most likely first."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    base = os.path.join(appdata, "Autodesk", "Revit")
    candidates = []
    if revit_version:
        candidates.append(os.path.join(
            base, "Autodesk Revit {0}".format(revit_version),
            "KeyboardShortcuts.xml"))
    try:
        # newest product folder first, in case the version wasn't passed
        for name in sorted(os.listdir(base), reverse=True):
            path = os.path.join(base, name, "KeyboardShortcuts.xml")
            if name.startswith("Autodesk Revit") and path not in candidates:
                candidates.append(path)
    except Exception:
        pass
    return candidates


def parse_shortcuts_xml(path):
    """Parse a Revit KeyboardShortcuts.xml into game items.

    Keeps only plain 2-4 character alphanumeric aliases (no Ctrl/F-key
    combos), dedupes by alias keeping the first, caps the pool size.
    """
    import clr
    clr.AddReference("System.Xml")
    from System.Xml import XmlDocument

    xdoc = XmlDocument()
    xdoc.Load(path)
    items, seen = [], set()
    for node in xdoc.SelectNodes("//ShortcutItem"):
        attrs = node.Attributes
        if attrs is None:
            continue

        def attr(name):
            a = attrs.GetNamedItem(name)
            return a.Value if a is not None else None

        shortcuts = attr("Shortcuts")
        command = (attr("CommandName") or "").strip()
        if not shortcuts or not command:
            continue
        alias = None
        for cand in shortcuts.split("#"):
            cand = cand.strip()
            if ALIAS_RE.match(cand):
                alias = cand.upper()
                break
        if not alias or alias in seen:
            continue
        paths = attr("Paths") or ""
        category = paths.split(";")[0].split(">")[0].strip() or "Revit"
        seen.add(alias)
        items.append({"alias": alias, "command": command,
                      "category": category})
        if len(items) >= MAX_POOL:
            break
    return items


def load_shortcut_pool(revit_version=None):
    """Best available shortcut pool.

    Returns:
        (items, source): source is a short human-readable description of
        where the keymap came from, shown on the start screen.
    """
    for path in shortcut_file_candidates(revit_version):
        try:
            if os.path.isfile(path):
                items = parse_shortcuts_xml(path)
                if len(items) >= 8:
                    return items, u"your {0}".format(os.path.basename(path))
        except Exception:
            continue
    return default_pool(), u"built-in defaults"
