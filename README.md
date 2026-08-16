# Sendit — pyRevit Extension

A personal pyRevit extension with productivity tools for Revit.

## Tools

**Sheet Manager** — Editable sheet grid with bulk renumber/rename, find & replace, batch create from CSV, duplicate, delete, revision manager, sheet sets, and PDF/CSV export with filename templating. Follows Revit's Dark/Light theme (Revit 2024+).

**Issue Manager** — Issue and archive drawings: exports issued sheets as PDFs into a dated folder, optionally exports matching DWGs, maintains a running issue register CSV, shows a sheets-vs-issues matrix, and creates a Drawing Issue Register schedule in Revit. Follows Revit's Dark/Light theme (Revit 2024+).

**View Manager** — A bulk, themed grid for views: filter, rename, apply a view template, bulk-set scale/detail/discipline (warned where a template governs the value), find & replace, jump to a view, flag views not on any sheet, and delete. *Templates…* opens a power-editor — edit template name/scale, toggle which parameters each template controls and which categories it shows, delete unused templates, and **export/import templates to JSON** for office-standard reuse across projects (name-resolved, with a mapping report). Complements Revit's Project Browser rather than replacing it — it owns the bulk + cleanup workflow. Follows Revit's Dark/Light theme (Revit 2024+).

**Sync Sprint** — A rhythm game that auto-launches when you hit Synchronize with Central, turning dead sync time into shortcut practice. Targets stream toward a hit line; type the shortcut alias before it crosses. Scoring weights toward your historically-missed shortcuts. See [SyncSprint-README.md](SyncSprint-README.md) for full details.

**Reload** — One-click pyRevit extension reload.

## Install

1. Copy (or clone) the `Sendit.extension` folder somewhere permanent.
2. In Revit: **pyRevit tab → Settings → Custom Extension Directories** → add the folder that *contains* `Sendit.extension` → Save & Reload.
   Or via CLI:
   ```
   pyrevit extensions paths add <path-to-parent-folder>
   ```
3. The **Sendit** tab appears in Revit's ribbon.

## Requirements

- [pyRevit](https://github.com/pyrevitlabs/pyRevit) 4.8+
- Revit 2022+ (Revit 2024+ for Dark/Light theme support)
