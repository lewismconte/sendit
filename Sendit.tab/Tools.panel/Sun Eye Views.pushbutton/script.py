# -*- coding: utf-8 -*-
__title__ = "Sun Eye Views"
__doc__   = """Version = 3.0
_____________________________________________________________________
Daylight array of sun-eye views (camera aligned to the sun vector),
fitted into an area you drag on a sheet.
Rows = solar dates, Columns = times (sunrise -> sunset).

Sun position is computed from the project's location + Angle to True
North, so each frame is correct. The 'SUN one' template is applied;
shadows are left off (hidden behind geometry in a sun-aligned view).

How-to: set Manage > Location (Melbourne, DST off), open a SHEET,
click, then drag a box.
_____________________________________________________________________
Author: YOUR NAME"""

import math
from Autodesk.Revit.DB import *
from Autodesk.Revit.UI.Selection import PickBoxStyle
from pyrevit import forms, script, revit

doc    = __revit__.ActiveUIDocument.Document   # type: Document
uidoc  = __revit__.ActiveUIDocument
output = script.get_output()

# SETTINGS
# ==================================================
NUM_IMAGES      = 5          # columns: time increments sunrise -> sunset (inclusive)
GAP             = 0.05       # paper-space gap between cells (feet)
TITLE_ALLOWANCE = 0.04       # paper-space height under each tile for its label (feet)
TEMPLATE_NAME   = 'SUN one'  # view template applied to every view ('' to skip)
TRUE_NORTH_SIGN = 1.0        # flip to -1.0 if a rotated model mirrors the sun
VIEW_PREFIX     = 'SUNEYE'
YEAR            = 2026
S0              = 100        # initial scale, used only for measuring

SOLAR_DATES = [              # (full, short label, month, day) - longest day first
    ('Summer Solstice', 'Summer',    12, 21),
    ('Autumn Equinox',  'Autumn Eq',  3, 20),
    ('Spring Equinox',  'Spring Eq',  9, 22),
    ('Winter Solstice', 'Winter',     6, 21),
]
PROHIBITED = set('\\:{}[]|;<>?`~/"')


# HELPERS
# ==================================================
def sanitize(s):
    return ''.join(c for c in s if c not in PROHIBITED).strip()

def hm(minutes):
    m = int(round(minutes)) % 1440
    return m // 60, m % 60

def t_name(minutes):
    h, m = hm(minutes); return '{:02d}{:02d}'.format(h, m)

def t_label(minutes):
    h, m = hm(minutes); return '{:02d}:{:02d}'.format(h, m)


# --- solar position (NOAA) ---
def _doy(y, mth, d):
    days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if (y % 4 == 0 and y % 100 != 0) or (y % 400 == 0):
        days[1] = 29
    return sum(days[:mth - 1]) + d

def _gamma(doy, hour):
    return 2.0 * math.pi / 365.0 * (doy - 1 + (hour - 12.0) / 24.0)

def _eqt(g):
    return 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                     - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))

def _decl(g):
    return (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))

def _clamp(v):
    return max(-1.0, min(1.0, v))

def solar_position(lat, lon_deg, tz, y, mth, d, minutes):
    """(altitude_rad, azimuth_rad) ; azimuth clockwise from North."""
    g    = _gamma(_doy(y, mth, d), minutes / 60.0)
    decl = _decl(g)
    ha   = math.radians((minutes + _eqt(g) + 4.0 * lon_deg - 60.0 * tz) / 4.0 - 180.0)
    elev = math.asin(_clamp(math.sin(lat) * math.sin(decl)
                            + math.cos(lat) * math.cos(decl) * math.cos(ha)))
    ce = math.cos(elev)
    if abs(ce) < 1e-6:
        return elev, 0.0
    sinA = -math.cos(decl) * math.sin(ha) / ce
    cosA = (math.sin(decl) - math.sin(lat) * math.sin(elev)) / (math.cos(lat) * ce)
    return elev, math.atan2(sinA, cosA)

def solar_day(lat, lon_deg, tz, y, mth, d):
    """(sunrise_min, sunset_min) minutes after local-standard midnight."""
    g    = _gamma(_doy(y, mth, d), 12.0)
    decl = _decl(g)
    cosH0 = _clamp((math.cos(math.radians(90.833)) - math.sin(lat) * math.sin(decl))
                   / (math.cos(lat) * math.cos(decl)))
    H0   = math.degrees(math.acos(cosH0))
    noon = 720.0 - 4.0 * lon_deg - _eqt(g) + 60.0 * tz
    return noon - 4.0 * H0, noon + 4.0 * H0

def sun_vector(elev, az, north_angle):
    ce = math.cos(elev)
    v  = XYZ(ce * math.sin(az), ce * math.cos(az), math.sin(elev))
    if abs(north_angle) > 1e-9:
        v = Transform.CreateRotation(XYZ.BasisZ, north_angle).OfVector(v)
    return v.Normalize()


# --- views ---
def perpendicular_up(forward):
    up = XYZ.BasisZ.Subtract(forward.Multiply(XYZ.BasisZ.DotProduct(forward)))
    return (up if up.GetLength() > 1e-6 else XYZ.BasisY).Normalize()

def model_center_size(doc):
    mn = mx = None
    for el in FilteredElementCollector(doc).WhereElementIsNotElementType():
        try:
            bb = el.get_BoundingBox(None)
        except:
            bb = None
        if not bb:
            continue
        if mn is None:
            mn = [bb.Min.X, bb.Min.Y, bb.Min.Z]; mx = [bb.Max.X, bb.Max.Y, bb.Max.Z]
        else:
            mn = [min(mn[0], bb.Min.X), min(mn[1], bb.Min.Y), min(mn[2], bb.Min.Z)]
            mx = [max(mx[0], bb.Max.X), max(mx[1], bb.Max.Y), max(mx[2], bb.Max.Z)]
    if mn is None:
        return XYZ(0, 0, 0), 100.0
    a, b = XYZ(*mn), XYZ(*mx)
    return a.Add(b).Multiply(0.5), b.DistanceTo(a)

def unique_name(doc, base):
    existing = [v.Name for v in FilteredElementCollector(doc).OfClass(View)]
    name, i = sanitize(base), 1
    while name in existing:
        i += 1; name = sanitize('{} ({})'.format(base, i))
    return name

def find_template(doc, name):
    if name:
        for v in FilteredElementCollector(doc).OfClass(View):
            if v.IsTemplate and v.Name == name:
                return v.Id
    return ElementId.InvalidElementId

def make_view(doc, vft, name, title, elev, az, target, cam_dist, north_angle, tmpl):
    view = View3D.CreateIsometric(doc, vft.Id)
    view.Name = unique_name(doc, name)
    p = view.get_Parameter(BuiltInParameter.VIEW_DESCRIPTION)
    if p and not p.IsReadOnly:
        p.Set(title)
    sd      = sun_vector(elev, az, north_angle)
    forward = sd.Negate().Normalize()
    up      = perpendicular_up(forward)
    if forward.CrossProduct(up).GetLength() > 1e-6:
        view.SetOrientation(ViewOrientation3D(target.Add(sd.Multiply(cam_dist)), up, forward))
    if tmpl != ElementId.InvalidElementId:
        try:
            view.ViewTemplateId = tmpl
        except:
            pass
    return view


# SETUP
# ==================================================
vft = next((v for v in FilteredElementCollector(doc).OfClass(ViewFamilyType)
            if v.ViewFamily == ViewFamily.ThreeDimensional), None)
if not vft:
    forms.alert('No 3D View Family Type found.', exitscript=True)

site = doc.SiteLocation
lat, lon, tz = site.Latitude, math.degrees(site.Longitude), site.TimeZone
if abs(lat) < 1e-6 and abs(site.Longitude) < 1e-6:
    forms.alert('Set Manage > Location (Melbourne) - project location is unset.', exitscript=True)

try:
    north_angle = -doc.ActiveProjectLocation.GetProjectPosition(XYZ.Zero).Angle * TRUE_NORTH_SIGN
except:
    north_angle = 0.0

target, diag = model_center_size(doc)
cam_dist = max(diag * 2.0, 50.0)
tmpl     = find_template(doc, TEMPLATE_NAME)

sheet = doc.ActiveView
if not isinstance(sheet, ViewSheet):
    forms.alert('Open the SHEET you want the array on, then run again.', exitscript=True)

try:
    pb = uidoc.Selection.PickBox(PickBoxStyle.Enclosing, 'Drag a box to fit the sun-eye array')
except:
    script.exit()

x0, x1 = sorted((pb.Min.X, pb.Max.X))
y0, y1 = sorted((pb.Min.Y, pb.Max.Y))
W, H = x1 - x0, y1 - y0
if W < 1e-3 or H < 1e-3:
    forms.alert('Picked area too small.', exitscript=True)

rows, cols = len(SOLAR_DATES), NUM_IMAGES
cell_w = (W - (cols - 1) * GAP) / cols
cell_h = (H - (rows - 1) * GAP) / rows
img_h  = cell_h - TITLE_ALLOWANCE
if cell_w <= 0 or img_h <= 0:
    forms.alert('Too many tiles for that area - bigger box or lower NUM_IMAGES.', exitscript=True)

# grid item: [row, col, minutes, view, viewport]
grid = []
for r, (full, short, month, day) in enumerate(SOLAR_DATES):
    rise, set_ = solar_day(lat, lon, tz, YEAR, month, day)
    for c in range(cols):
        mins = rise + (set_ - rise) * (c / float(cols - 1) if cols > 1 else 0.5)
        grid.append([r, c, mins, None, None])

warnings = []
if tmpl == ElementId.InvalidElementId and TEMPLATE_NAME:
    warnings.append("Template '{}' not found - skipped.".format(TEMPLATE_NAME))

# STAGE A: create + orient + template
with revit.Transaction('Sun Eye - create views'):
    for item in grid:
        r, c, mins = item[0], item[1], item[2]
        short, month, day = SOLAR_DATES[r][1], SOLAR_DATES[r][2], SOLAR_DATES[r][3]
        elev, az = solar_position(lat, lon, tz, YEAR, month, day, mins)
        item[3] = make_view(doc, vft,
                            '{} R{}C{} {} {}'.format(VIEW_PREFIX, r, c, short, t_name(mins)),
                            '{} {}'.format(short, t_label(mins)),
                            elev, az, target, cam_dist, north_angle, tmpl)

# STAGE B: place, scale to fit, centre
final_scale = S0
with revit.Transaction('Sun Eye - place array'):
    for item in grid:
        if Viewport.CanAddViewToSheet(doc, sheet.Id, item[3].Id):
            item[4] = Viewport.Create(doc, sheet.Id, item[3].Id, XYZ(0, 0, 0))
        try:
            item[3].Scale = S0
        except:
            pass
    doc.Regenerate()

    big = 0.0
    for item in grid:
        if item[4]:
            o = item[4].GetBoxOutline()
            big = max(big, (o.MaximumPoint.X - o.MinimumPoint.X) / cell_w,
                           (o.MaximumPoint.Y - o.MinimumPoint.Y) / img_h)
    if big > 0:
        final_scale = max(1, int(math.ceil(S0 * big)))

    locked = False
    for item in grid:
        if item[4]:
            try:
                item[3].Scale = final_scale
            except:
                locked = True
    doc.Regenerate()

    left, top = x0, y1
    for item in grid:
        r, c, vp = item[0], item[1], item[4]
        if vp:
            cx = left + cell_w / 2.0 + c * (cell_w + GAP)
            cy = top - r * (cell_h + GAP) - img_h / 2.0
            vp.SetBoxCenter(XYZ(cx, cy, 0))

if locked:
    warnings.append("Couldn't set scale - remove View Scale from the '{}' template.".format(TEMPLATE_NAME))

# REPORT
# ==================================================
output.print_md('# Sun Eye - Daylight Array')
output.print_md('{} x {} = **{}** tiles on **{} - {}**, scale **1:{}**.'
                .format(rows, cols, rows * cols, sheet.SheetNumber, sheet.Name, final_scale))
for w in warnings:
    output.print_md('- {}'.format(w))
