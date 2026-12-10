#! python3
"""
Shank Trim Cutter  (Rhino 8)

Adds a V-shaped cutting surface for trimming off the part of a ring shank
that runs up into the top of the ring (head, bezel, gallery).

The cutter is always built the same way, with no picking:
  - a 90 degree V seen from the Front view, with its point at the world
    origin and opening upward (+Z)
  - each side reaches CUTTER_REACH mm out (X) and up (Z) from the origin
  - CUTTER_THICKNESS mm thick front to back (Y), centered on the origin
  - on layer "Cutting Objects" (created if missing), named "Shank Trim Cutter"

Any cutter already in the file is left alone; each run adds a new one.
The new cutter is left selected so it's ready for Split / BooleanSplit.
The whole step undoes at once.

Alias:
  STC                ! _-RunPythonScript "<path>/Shank Trim Cutter.py"
"""
import Rhino
import scriptcontext as sc
import System
import System.Drawing

# Size in model units (the ring files are in millimeters).
CUTTER_REACH = 14.0      # how far each side of the V reaches out and up
CUTTER_THICKNESS = 5.0  # front-to-back depth along Y

CUTTER_NAME = "Shank Trim Cutter"
CUTTER_LAYER = "Cutting Objects"
# Orange, the color the layer already has in the ring files. Only used when
# the layer has to be created.
CUTTER_LAYER_COLOR = System.Drawing.Color.FromArgb(255, 118, 9)


def get_layer_index(doc, name):
    """Index of the top-level layer called name, creating it if needed."""
    index = doc.Layers.FindByFullPath(name, -1)
    if index >= 0:
        return index
    layer = Rhino.DocObjects.Layer()
    layer.Name = name
    layer.Color = CUTTER_LAYER_COLOR
    return doc.Layers.Add(layer)


def build_cutter():
    """The V as one open polysurface of two flat faces; None on failure."""
    r = CUTTER_REACH
    y = CUTTER_THICKNESS / 2.0
    P = Rhino.Geometry.Point3d
    tol = sc.doc.ModelAbsoluteTolerance

    # Corners go around each face in order. Both faces share the bottom
    # edge along Y at the origin, which is where they join.
    left = Rhino.Geometry.Brep.CreateFromCornerPoints(
        P(0, -y, 0), P(-r, -y, r), P(-r, y, r), P(0, y, 0), tol)
    right = Rhino.Geometry.Brep.CreateFromCornerPoints(
        P(0, -y, 0), P(0, y, 0), P(r, y, r), P(r, -y, r), tol)
    if left is None or right is None:
        return None

    joined = Rhino.Geometry.Brep.JoinBreps([left, right], tol)
    if not joined or len(joined) != 1:
        return None
    return joined[0]


def main():
    doc = sc.doc
    cutter = build_cutter()
    if cutter is None:
        print("Shank Trim Cutter: could not build the cutter.")
        return

    undo_id = doc.BeginUndoRecord("Shank Trim Cutter")
    try:
        attrs = doc.CreateDefaultAttributes()
        attrs.LayerIndex = get_layer_index(doc, CUTTER_LAYER)
        attrs.Name = CUTTER_NAME
        new_id = doc.Objects.AddBrep(cutter, attrs)
    finally:
        doc.EndUndoRecord(undo_id)

    if new_id == System.Guid.Empty:
        print("Shank Trim Cutter: could not add the cutter to the file.")
        return

    # Leave only the new cutter selected.
    doc.Objects.UnselectAll()
    doc.Objects.Select(new_id)
    doc.Views.Redraw()
    print("Shank Trim Cutter: added on layer '{}'.".format(CUTTER_LAYER))


if __name__ == "__main__":
    main()
