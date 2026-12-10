#! python3
"""
Shank Trim Cutter  (Rhino 8)

Adds a V-shaped cutting surface for trimming off the part of a ring shank
that runs up into the top of the ring (head, bezel, gallery).

Running the command shows a see-through preview of the cutter with handles,
and options on the command line like other Rhino commands:

  Mirror=On:   Mirror  Angle               Length  Width  Drop
  Mirror=Off:  Mirror  AngleL  AngleR      Length  Width  Drop

  Mirror  On: both sides share one Angle. Off: each side has its own.
          Turning it off gives AngleL = -Angle and AngleR = +Angle;
          turning it back on uses the right side's angle for both.
  Angle   each side's tilt in degrees from straight up (world Z).
          Left is negative, right is positive. 45 gives a 90 degree V.
  Length  how far each side runs along its slant from the point of the V.
  Width   front-to-back thickness along world Y, centered on Y=0.
  Drop    height of the point of the V above (+) or below (-) the origin.

Click an option (or type its underlined letter), type a value and press
Enter to get back to the main prompt. Or drag a handle: press on it, move,
and let go. Each handle changes one setting only:
  yellow  middle of each side      Angle (that side, or both with Mirror)
  red     middle of each top edge  Length (shared by both sides)
  blue    front end of the point   Width
  white   the point of the V       Drop
A view shows only the handles that can move in it: for example the Front
view has no Width handle, and the Top view shows only Width.

Enter adds the cutter on layer "Cutting Objects" (created if missing),
named "Shank Trim Cutter", and leaves it selected, ready for Split or
BooleanSplit. Esc cancels and adds nothing. Existing cutters are left
alone. The settings are remembered for the next run in this Rhino session.
The whole step undoes at once.

Alias:
  STC                ! _-RunPythonScript "<path>/Shank Trim Cutter.py"
"""
import math

import Rhino
import scriptcontext as sc
import System
import System.Drawing

CUTTER_NAME = "Shank Trim Cutter"
CUTTER_LAYER = "Cutting Objects"

# Starting values (model units are millimeters in the ring files). Length
# 19.8 is the slant of the original cutter, which reached 14 mm out and up.
DEFAULTS = {
    "mirror": True,
    "angle_l": -45.0,
    "angle_r": 45.0,
    "length": 19.8,
    "width": 5.0,
    "drop": 0.0,
}
STICKY_KEY = "ShankTrimCutter.settings"

# Limits. Each side tilts between MIN_ANGLE and MAX_ANGLE from straight up,
# the left side toward -X and the right side toward +X.
MIN_ANGLE = 0.5
MAX_ANGLE = 89.0
MIN_LENGTH = 0.5
MIN_WIDTH = 0.1

# Display
ORANGE = System.Drawing.Color.FromArgb(255, 118, 9)   # layer color too
PREVIEW_TRANSPARENCY = 0.6                            # 0 solid, 1 invisible
HANDLE_COLORS = {
    "angle": System.Drawing.Color.Yellow,
    "length": System.Drawing.Color.Red,
    "width": System.Drawing.Color.FromArgb(40, 90, 255),
    "drop": System.Drawing.Color.White,
}
HANDLE_RADIUS = 5         # pixels
HANDLE_HOVER_RADIUS = 8
PICK_RADIUS = 12          # how close a click must be to grab a handle

P = Rhino.Geometry.Point3d
V = Rhino.Geometry.Vector3d


# --- Settings and geometry --------------------------------------------------

def load_settings():
    s = dict(DEFAULTS)
    saved = sc.sticky.get(STICKY_KEY)
    if isinstance(saved, dict):
        s.update(saved)
    return s


def side_dir(angle_deg):
    """Unit direction of a side tilted angle_deg from +Z toward +X."""
    a = math.radians(angle_deg)
    return V(math.sin(a), 0.0, math.cos(a))


def clamp(value, low, high):
    return max(low, min(high, value))


def set_angle(s, side, value):
    """Set one side's angle (side 'l' or 'r'), respecting Mirror and limits.
    The left side is always negative and the right side always positive."""
    if s["mirror"]:
        a = clamp(abs(value), MIN_ANGLE, MAX_ANGLE)
        s["angle_l"], s["angle_r"] = -a, a
    elif side == "l":
        s["angle_l"] = clamp(value, -MAX_ANGLE, -MIN_ANGLE)
    else:
        s["angle_r"] = clamp(value, MIN_ANGLE, MAX_ANGLE)


def set_mirror(s, on):
    s["mirror"] = on
    if on:
        # Both sides take the right side's angle, mirrored.
        set_angle(s, "r", s["angle_r"])


def apex(s):
    return P(0.0, 0.0, s["drop"])


def tip(s, side):
    angle = s["angle_l"] if side == "l" else s["angle_r"]
    return apex(s) + side_dir(angle) * s["length"]


def build_cutter(s):
    """The V as one open polysurface of two flat faces; None on failure."""
    tol = sc.doc.ModelAbsoluteTolerance
    dy = V(0.0, s["width"] / 2.0, 0.0)
    a = apex(s)
    tl, tr = tip(s, "l"), tip(s, "r")
    # Corners go around each face in order; the faces share the edge
    # through the point of the V, which is where they join.
    left = Rhino.Geometry.Brep.CreateFromCornerPoints(
        a - dy, tl - dy, tl + dy, a + dy, tol)
    right = Rhino.Geometry.Brep.CreateFromCornerPoints(
        a - dy, a + dy, tr + dy, tr - dy, tol)
    if left is None or right is None:
        return None
    joined = Rhino.Geometry.Brep.JoinBreps([left, right], tol)
    if not joined or len(joined) != 1:
        return None
    return joined[0]


def handles(s):
    """List of (key, kind, point). key is unique; kind picks the color."""
    a = apex(s)
    out = []
    for side in ("l", "r"):
        t = tip(s, side)
        out.append(("angle_" + side, "angle", (a + t) / 2.0))
        out.append(("length_" + side, "length", t))
    # Front end of the edge through the point (-Y faces the Front view).
    out.append(("width", "width", a - V(0.0, s["width"] / 2.0, 0.0)))
    out.append(("drop", "drop", a))
    return out


def handle_usable(kind, viewport):
    """False when a handle can't move in this view: Width when looking along
    Y (Front view), Drop when looking along Z (Top view), and Angle/Length
    when the Front plane is seen edge-on (Top view). Hiding these keeps
    handles from stacking on the same spot, e.g. Width over Drop in Front."""
    look = viewport.CameraDirection
    size = look.Length or 1.0
    along_y = abs(look.Y) / size
    along_z = abs(look.Z) / size
    if kind == "width":
        return along_y < 0.95
    if kind == "drop":
        return along_z < 0.95
    return along_y > 0.2


# --- Drawing -----------------------------------------------------------------

class Preview(object):
    """What is drawn: the settings, the cutter built from them, and which
    handle is under the mouse or being dragged."""

    def __init__(self, settings):
        self.settings = settings
        self.brep = None
        self.hover = None
        # While a handle is dragged, the drag draws the preview itself and
        # the conduit stays out of the way (see drag_handle).
        self.dragging = False
        self.material = Rhino.Display.DisplayMaterial(ORANGE, PREVIEW_TRANSPARENCY)
        self.rebuild()

    def rebuild(self):
        self.brep = build_cutter(self.settings)

    def bounding_box(self):
        # Built from a point list: BoundingBox is a .NET struct, and changing
        # one in place from Python can silently change a copy instead.
        pts = [pt for _, _, pt in handles(self.settings)]
        if self.brep is not None:
            box = self.brep.GetBoundingBox(False)
            pts += [box.Min, box.Max]
        return Rhino.Geometry.BoundingBox(pts)

    def draw_cutter(self, display):
        if self.brep is None:
            return
        display.DrawBrepShaded(self.brep, self.material)
        display.DrawBrepWires(self.brep, ORANGE)

    def draw_handles(self, display, viewport):
        s = self.settings
        a = apex(s)
        # Guide lines: each side's center line, and the width edge.
        for side in ("l", "r"):
            display.DrawLine(Rhino.Geometry.Line(a, tip(s, side)), HANDLE_COLORS["length"], 1)
        dy = V(0.0, s["width"] / 2.0, 0.0)
        display.DrawLine(Rhino.Geometry.Line(a - dy, a + dy), HANDLE_COLORS["width"], 2)
        for key, kind, pt in handles(s):
            if not handle_usable(kind, viewport):
                continue
            hot = key == self.hover
            display.DrawPoint(
                pt,
                Rhino.Display.PointStyle.RoundActivePoint if hot
                else Rhino.Display.PointStyle.RoundControlPoint,
                HANDLE_HOVER_RADIUS if hot else HANDLE_RADIUS,
                HANDLE_COLORS[kind])


class PreviewConduit(Rhino.Display.DisplayConduit):
    """Keeps the preview on screen while the command waits for input."""

    def __init__(self, preview):
        super().__init__()
        self.preview = preview

    def CalculateBoundingBox(self, e):
        e.IncludeBoundingBox(self.preview.bounding_box())

    def PostDrawObjects(self, e):
        if not self.preview.dragging:
            self.preview.draw_cutter(e.Display)

    def DrawForeground(self, e):
        if not self.preview.dragging:
            self.preview.draw_handles(e.Display, e.Viewport)


# --- Handles -----------------------------------------------------------------

def handle_at(settings, viewport, window_point):
    """Key of the handle within PICK_RADIUS pixels of window_point, or None."""
    best, best_dist = None, PICK_RADIUS
    for key, kind, pt in handles(settings):
        if not handle_usable(kind, viewport):
            continue
        screen = viewport.WorldToClient(pt)
        dist = math.hypot(screen.X - window_point.X, screen.Y - window_point.Y)
        if dist <= best_dist:
            best, best_dist = key, dist
    return best


def apply_drag(s, key, pt):
    """Change only the setting that handle key controls, from point pt."""
    a = apex(s)
    if key.startswith("angle_"):
        # Angle of the mouse around the point of the V, in the Front plane.
        set_angle(s, key[-1], math.degrees(math.atan2(pt.X, pt.Z - a.Z)))
    elif key.startswith("length_"):
        angle = s["angle_l"] if key[-1] == "l" else s["angle_r"]
        s["length"] = max(MIN_LENGTH, (pt - a) * side_dir(angle))
    elif key == "width":
        s["width"] = max(MIN_WIDTH, 2.0 * abs(pt.Y))
    elif key == "drop":
        s["drop"] = pt.Z


def drag_handle(preview, key):
    """Track the mouse until the button comes up. False if cancelled."""
    s = preview.settings
    before = dict(s)
    a = apex(s)

    gp = Rhino.Input.Custom.GetPoint()
    gp.SetCommandPrompt("Release to set " + key.split("_")[0].capitalize())
    gp.PermitObjectSnap(False)
    if key == "width":
        gp.Constrain(Rhino.Geometry.Line(a, a + V(0.0, 1.0, 0.0)))
    elif key == "drop":
        gp.Constrain(Rhino.Geometry.Line(a, a + V(0.0, 0.0, 1.0)))
    else:
        # Angle and Length handles move in the Front (world XZ) plane.
        gp.Constrain(Rhino.Geometry.Plane.WorldZX, False)

    # Rhino redraws only the dynamic part of the view as the mouse moves,
    # so the live preview is drawn here rather than by the conduit.
    def on_draw(sender, e):
        apply_drag(s, key, e.CurrentPoint)
        preview.rebuild()
        preview.draw_cutter(e.Display)
        preview.draw_handles(e.Display, e.Viewport)

    gp.DynamicDraw += on_draw
    preview.dragging = True
    sc.doc.Views.Redraw()
    try:
        result = gp.Get(True)   # True: finish when the mouse button comes up
    finally:
        preview.dragging = False
    if result == Rhino.Input.GetResult.Point:
        apply_drag(s, key, gp.Point())
        preview.rebuild()
        return True
    s.clear()
    s.update(before)
    preview.rebuild()
    return False


# --- Command -----------------------------------------------------------------

def get_layer_index(doc, name):
    """Index of the top-level layer called name, creating it if needed."""
    index = doc.Layers.FindByFullPath(name, -1)
    if index >= 0:
        return index
    layer = Rhino.DocObjects.Layer()
    layer.Name = name
    layer.Color = ORANGE
    return doc.Layers.Add(layer)


def add_cutter(doc, brep):
    undo_id = doc.BeginUndoRecord("Shank Trim Cutter")
    try:
        attrs = doc.CreateDefaultAttributes()
        attrs.LayerIndex = get_layer_index(doc, CUTTER_LAYER)
        attrs.Name = CUTTER_NAME
        new_id = doc.Objects.AddBrep(brep, attrs)
    finally:
        doc.EndUndoRecord(undo_id)
    if new_id == System.Guid.Empty:
        return None
    doc.Objects.UnselectAll()
    doc.Objects.Select(new_id)
    return new_id


def ask(preview):
    """One round of the main prompt. Returns 'done', 'cancel' or 'again'."""
    s = preview.settings
    gp = Rhino.Input.Custom.GetPoint()
    gp.SetCommandPrompt("Drag a handle, or press Enter to add the cutter")
    gp.AcceptNothing(True)
    gp.PermitObjectSnap(False)
    # Only the mouse's screen position matters here, but Rhino refuses a
    # click it can't turn into a 3D point. By default that point is on the
    # CPlane, so with a low camera any handle above the horizon couldn't be
    # clicked. A plane facing the camera can always be hit.
    gp.ConstrainToTargetPlane()

    # Option values live in these objects; Rhino updates them when a value
    # is typed, and they're read back below.
    opt_mirror = Rhino.Input.Custom.OptionToggle(s["mirror"], "Off", "On")
    opt_angle = Rhino.Input.Custom.OptionDouble(s["angle_r"], MIN_ANGLE, MAX_ANGLE)
    opt_left = Rhino.Input.Custom.OptionDouble(s["angle_l"], -MAX_ANGLE, -MIN_ANGLE)
    opt_right = Rhino.Input.Custom.OptionDouble(s["angle_r"], MIN_ANGLE, MAX_ANGLE)
    opt_length = Rhino.Input.Custom.OptionDouble(s["length"], MIN_LENGTH, 1000.0)
    opt_width = Rhino.Input.Custom.OptionDouble(s["width"], MIN_WIDTH, 1000.0)
    opt_drop = Rhino.Input.Custom.OptionDouble(s["drop"])

    gp.AddOptionToggle("Mirror", opt_mirror)
    if s["mirror"]:
        gp.AddOptionDouble("Angle", opt_angle)
    else:
        gp.AddOptionDouble("AngleL", opt_left)
        gp.AddOptionDouble("AngleR", opt_right)
    gp.AddOptionDouble("Length", opt_length)
    gp.AddOptionDouble("Width", opt_width)
    gp.AddOptionDouble("Drop", opt_drop)

    def on_hover(sender, e):
        key = handle_at(s, e.Viewport, e.WindowPoint)
        if key != preview.hover:
            preview.hover = key
            sc.doc.Views.Redraw()

    gp.MouseMove += on_hover
    result = gp.Get()   # returns as soon as the mouse button goes down

    if result == Rhino.Input.GetResult.Nothing:
        return "done"
    if result == Rhino.Input.GetResult.Option:
        if opt_mirror.CurrentValue != s["mirror"]:
            set_mirror(s, opt_mirror.CurrentValue)
        elif s["mirror"]:
            set_angle(s, "r", opt_angle.CurrentValue)
        else:
            set_angle(s, "l", opt_left.CurrentValue)
            set_angle(s, "r", opt_right.CurrentValue)
        s["length"] = opt_length.CurrentValue
        s["width"] = opt_width.CurrentValue
        s["drop"] = opt_drop.CurrentValue
        preview.rebuild()
        return "again"
    if result == Rhino.Input.GetResult.Point:
        view = gp.View()
        key = handle_at(s, view.ActiveViewport, gp.Point2d()) if view else None
        if key:
            preview.hover = key
            drag_handle(preview, key)
        return "again"
    return "cancel"


def main():
    doc = sc.doc
    preview = Preview(load_settings())
    conduit = PreviewConduit(preview)
    conduit.Enabled = True
    doc.Views.Redraw()
    try:
        while True:
            outcome = ask(preview)
            if outcome != "again":
                break
    finally:
        conduit.Enabled = False
        doc.Views.Redraw()

    if outcome != "done":
        return
    sc.sticky[STICKY_KEY] = dict(preview.settings)
    if preview.brep is None or add_cutter(doc, preview.brep) is None:
        print("Shank Trim Cutter: could not add the cutter.")
        return
    doc.Views.Redraw()
    print("Shank Trim Cutter: added on layer '{}'.".format(CUTTER_LAYER))


if __name__ == "__main__":
    main()
