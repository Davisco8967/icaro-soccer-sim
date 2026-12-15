"""ICARO Sim Export: Autodesk Fusion script that writes the open robot design as a
`<document>.icaro.zip` for ICARO Sim (format 1, see docs/FUSION.md).

The pure part (OBJ text, robot.json, names, triangle budget, zip) does not import adsk, so
tests/unit/test_fusion_export.py runs it without Fusion. Only run() and the functions whose
name starts with "_fusion" talk to Fusion, and they import adsk lazily.

Fusion API pages checked (help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/...):
- WritingDebugging_UM.htm: script folder, .py and .manifest share the name; manifest keys
  (the current Scripts and Add-Ins dialog uses "autodeskProduct": "Fusion"); run(context).
- core_Application.htm: get, userInterface, activeProduct, activeDocument, preferences.
- GeneralPreferences.htm, GeneralPreferences_defaultModelingOrientation.htm (via
  Preferences.generalPreferences), DefaultModelingOrientations.htm (adsk.core:
  YUpModelingOrientation = 0, ZUpModelingOrientation = 1).
- Component.htm: bRepBodies, occurrences, partNumber, description, name,
  physicalProperties, getPhysicalProperties; Component_getPhysicalProperties.htm,
  CalculationAccuracy.htm (Low = 0, Medium = 1, High = 2, VeryHigh = 3).
- Occurrence.htm: name, component, childOccurrences, bRepBodies, isVisible;
  Occurrence_bRepBodies.htm ("Returns the body proxies for the B-Rep bodies in the component
  referenced by this occurrence").
- BRepBody.htm: appearance, boundingBox, isVisible, isSolid, meshManager, physicalProperties,
  name, material; MeshManager.htm: createMeshCalculator.
- TriangleMeshCalculator.htm, TriangleMeshCalculator_setQuality.htm (TriangleMeshQualityOptions:
  Low = LOD 8, Normal = 11, High = 13, VeryHigh = 15), surfaceTolerance in cm;
  fusion_TriangleMesh.htm: nodeCoordinatesAsDouble, nodeIndices, triangleCount.
- fusion_PhysicalProperties.htm: mass in kg, centerOfMass; BoundingBox3D.htm: minPoint, maxPoint.
- core_Appearance.htm, Appearance_color.htm (preview API, July 2026; maps to the
  opaque_albedo / metal_f0 / transparent_color properties), core_Properties.htm (count, item,
  itemById, itemByName), ColorProperty.htm (value, null with a texture), Color.htm (red, green,
  blue 0..255).
- FileDialog.htm, FileDialog_showSave.htm, DialogResults.htm (DialogOK = 0),
  UserInterface_messageBox.htm.
Not stated by the docs: whether TriangleMeshCalculator on a body proxy returns root-space
coordinates and the unit of PhysicalProperties.centerOfMass (cm assumed, like every API
length). The script compares each mesh with the body's bounding box and warns if they differ.
"""

import io
import json
import os
import zipfile

GENERATOR = "ICARO Sim Export 1.0"
FORMAT = 1
MAX_TRIANGLES = 200000
CM = 0.01  # Fusion API lengths are in cm; the export is in metres
EXTENSION = ".icaro.zip"
# Tessellation levels tried in order until the whole robot fits MAX_TRIANGLES: Fusion quality
# presets first, then absolute surface tolerances in cm.
MESH_LEVELS = (
    {"qualita": "NormalQualityTriangleMesh"},
    {"qualita": "LowQualityTriangleMesh"},
    {"tolleranza": 0.1},
    {"tolleranza": 0.25},
    {"tolleranza": 0.5},
    {"tolleranza": 1.0},
)
# Appearance property ids of the primary colour (Appearance.color page) and common names.
COLOUR_IDS = ("opaque_albedo", "metal_f0", "transparent_color")
COLOUR_NAMES = ("Color", "Colore")
# DefaultModelingOrientations values (adsk.core).
ORIENTATIONS = {0: "y", 1: "z"}
BAD_FILENAME = '<>:"/\\|?*'
BBOX_TOLERANCE = 0.002  # m: mesh vs body bounding box, beyond this the export warns


# ---------------------------------------------------------------- pure logic (no adsk)

def metres(value_cm, digits=6):
    """A Fusion length (cm) in metres, rounded to a micrometre."""
    value = round(float(value_cm) * CM, digits)
    return 0.0 if value == 0 else value  # no "-0.0"


def point_m(xyz_cm):
    """A point (x, y, z) in cm as a list in metres, or None."""
    if xyz_cm is None:
        return None
    return [metres(c) for c in xyz_cm]


def number_text(value):
    """Short text of a coordinate in metres (micrometre precision, no trailing zeros)."""
    text = ("%.6f" % value).rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def triangle_count(indices):
    return len(indices) // 3


def obj_text(coords_cm, indices):
    """OBJ text of a triangle mesh: coords_cm is the flat x, y, z list in cm (as
    TriangleMesh.nodeCoordinatesAsDouble), indices the flat 0-based triangle list (as
    TriangleMesh.nodeIndices). Only "v x y z" in metres and "f a b c" with 1-based indices."""
    if len(coords_cm) % 3 or len(indices) % 3:
        raise ValueError("mesh arrays are not multiples of 3")
    nodes = len(coords_cm) // 3
    lines = []
    for i in range(nodes):
        x, y, z = coords_cm[3 * i:3 * i + 3]
        lines.append("v %s %s %s" % (number_text(x * CM), number_text(y * CM), number_text(z * CM)))
    for t in range(len(indices) // 3):
        a, b, c = indices[3 * t:3 * t + 3]
        if not (0 <= a < nodes and 0 <= b < nodes and 0 <= c < nodes):
            raise ValueError("triangle index out of range")
        lines.append("f %d %d %d" % (a + 1, b + 1, c + 1))
    return "\n".join(lines) + "\n"


def mesh_bounds_cm(coords_cm):
    """(min, max) of a flat coordinate list, or (None, None) if empty."""
    if not coords_cm:
        return None, None
    xs, ys, zs = coords_cm[0::3], coords_cm[1::3], coords_cm[2::3]
    return [min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]


def boxes_match(min_a, max_a, min_b, max_b, tolerance_m=BBOX_TOLERANCE):
    """True if two boxes in cm have the same corners within tolerance_m metres."""
    if None in (min_a, max_a, min_b, max_b):
        return True
    pairs = list(zip(min_a, min_b)) + list(zip(max_a, max_b))
    return all(abs(a - b) * CM <= tolerance_m for a, b in pairs)


def choose_level(tessellate, levels=MESH_LEVELS, budget=MAX_TRIANGLES):
    """Tessellate with each level in order until the total triangle count fits the budget.
    tessellate(level) returns a list of (coords_cm, indices). Returns (level, meshes, fits);
    if no level fits, the last (coarsest) one with fits False."""
    level, meshes = None, []
    for level in levels:
        meshes = tessellate(level)
        if sum(triangle_count(indices) for _, indices in meshes) <= budget:
            return level, meshes, True
    return level, meshes, False


def colour_from_rgb(red, green, blue):
    """A Fusion Color (0..255 channels) as [r, g, b] in 0..1, or None."""
    try:
        channels = [float(red), float(green), float(blue)]
    except (TypeError, ValueError):
        return None
    if any(c < 0 or c > 255 for c in channels):
        return None
    return [round(c / 255.0, 4) for c in channels]


def alto_from_orientation(value):
    """"y", "z" or None from a DefaultModelingOrientations value."""
    try:
        return ORIENTATIONS.get(int(value))
    except (TypeError, ValueError):
        return None


def mesh_name(index):
    return "mesh/%d.obj" % index


def part_entry(body, path, codes, descriptions, index, colour, mass, centre_cm, min_cm, max_cm,
               triangles):
    """One entry of robot.json "parti"; lengths are given in cm and written in metres."""
    return {
        "corpo": body,
        "percorso": list(path),
        "codici": [c or "" for c in codes],
        "descrizioni": [d or "" for d in descriptions],
        "mesh": mesh_name(index),
        "colore": colour,
        "massa": None if mass is None else round(float(mass), 6),
        "baricentro": point_m(centre_cm),
        "min": point_m(min_cm),
        "max": point_m(max_cm),
        "triangoli": int(triangles),
    }


def robot_document(document, alto, mass, centre_cm, parts):
    """The robot.json object (format 1)."""
    return {
        "formato": FORMAT,
        "generatore": GENERATOR,
        "documento": document or "",
        "alto": alto if alto in ("y", "z") else None,
        "massa": None if mass is None else round(float(mass), 6),
        "baricentro": point_m(centre_cm),
        "parti": list(parts),
    }


def save_name(document):
    """Default file name for the save dialog: "<document>.icaro.zip", safe on Windows and macOS."""
    name = "".join("_" if c in BAD_FILENAME or ord(c) < 32 else c for c in (document or ""))
    name = name.strip().strip(".")
    return (name or "robot") + EXTENSION


def with_extension(path):
    """The chosen path ending in .icaro.zip ("x.zip" becomes "x.icaro.zip")."""
    lower = path.lower()
    if lower.endswith(EXTENSION):
        return path
    if lower.endswith(".zip"):
        path = path[:-4]
    return path + EXTENSION


def export_bytes(robot, objs):
    """The .icaro.zip content: robot.json and mesh/<i>.obj, objs in the order of the parts."""
    if len(objs) != len(robot["parti"]):
        raise ValueError("one OBJ per part is needed")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("robot.json", json.dumps(robot, ensure_ascii=False, indent=1).encode("utf-8"))
        for part, text in zip(robot["parti"], objs):
            archive.writestr(part["mesh"], text.encode("utf-8"))
    return buffer.getvalue()


def write_export(path, robot, objs):
    """Write the zip atomically (a temporary file next to it, then a rename)."""
    data = export_bytes(robot, objs)
    temporary = path + ".tmp"
    with open(temporary, "wb") as f:
        f.write(data)
    os.replace(temporary, path)
    return len(data)


def part_label(part):
    return " / ".join(list(part["percorso"]) + [part["corpo"]])


def summary_text(robot, path, warnings):
    """Final message (Italian) for the team."""
    parts = robot["parti"]
    triangles = sum(p["triangoli"] for p in parts)
    mass = robot["massa"]
    lines = [
        "Esportazione completata: %s" % os.path.basename(path),
        "",
        "Corpi: %d" % len(parts),
        "Triangoli: %d" % triangles,
        "Massa: %s" % ("%.3f kg" % mass if mass is not None else "sconosciuta"),
        "Asse verso l'alto: %s" % (robot["alto"].upper() if robot["alto"] else "da dedurre (dalle ruote)"),
    ]
    if warnings:
        lines += ["", "Avvisi:"] + ["- " + w for w in warnings]
    lines += ["", "In ICARO Sim: scheda Robot, \"Importa da Fusion\"."]
    return "\n".join(lines)


def mass_warnings(parts):
    """Warnings for bodies whose mass Fusion could not give (no material or not a solid)."""
    return ["%s: nessuna massa (manca il materiale o non è un solido): non conta nella massa"
            % part_label(p) for p in parts if not p["massa"]]


# ---------------------------------------------------------------- Fusion side

def _fusion_collection(collection):
    """Items of a Fusion collection by index (count/item)."""
    if collection is None:
        return []
    return [collection.item(i) for i in range(collection.count)]


def _fusion_bodies(design):
    """Visible B-Rep bodies with their occurrence chain from the root: [(body, [occ, ...])].
    Bodies of occurrences are proxies, so their geometry is in root (design) space."""
    root = design.rootComponent
    found = [(body, []) for body in _fusion_collection(root.bRepBodies) if body.isVisible]

    def walk(occurrences, chain):
        for occurrence in occurrences:
            if not occurrence.isVisible:
                continue
            here = chain + [occurrence]
            found.extend((body, here) for body in _fusion_collection(occurrence.bRepBodies)
                         if body.isVisible)
            walk(_fusion_collection(occurrence.childOccurrences), here)

    walk(_fusion_collection(root.occurrences), [])
    return found


def _fusion_point(point):
    return None if point is None else [point.x, point.y, point.z]


def _fusion_colour(body):
    import adsk.core
    try:
        appearance = body.appearance
        if appearance is None:
            return None
        properties = appearance.appearanceProperties
        candidates = []
        for key in COLOUR_IDS:
            try:
                candidates.append(properties.itemById(key))
            except Exception:
                pass
        for key in COLOUR_NAMES:
            try:
                candidates.append(properties.itemByName(key))
            except Exception:
                pass
        candidates += _fusion_collection(properties)
        for candidate in candidates:
            prop = adsk.core.ColorProperty.cast(candidate) if candidate else None
            if prop and prop.value:
                colour = prop.value
                return colour_from_rgb(colour.red, colour.green, colour.blue)
        colour = getattr(appearance, "color", None)  # preview API (July 2026)
        if colour:
            return colour_from_rgb(colour.red, colour.green, colour.blue)
    except Exception:
        pass
    return None


def _fusion_mass(body):
    try:
        properties = body.physicalProperties
        return properties.mass, _fusion_point(properties.centerOfMass)
    except Exception:
        return None, None


def _fusion_tessellate(bodies, level):
    import adsk.fusion
    meshes = []
    for body in bodies:
        coords, indices = [], []
        try:
            calculator = body.meshManager.createMeshCalculator()
            if "qualita" in level:
                calculator.setQuality(getattr(adsk.fusion.TriangleMeshQualityOptions, level["qualita"]))
            else:
                calculator.surfaceTolerance = level["tolleranza"]
            mesh = calculator.calculate()
            if mesh:
                coords, indices = list(mesh.nodeCoordinatesAsDouble), list(mesh.nodeIndices)
        except Exception:
            coords, indices = [], []
        meshes.append((coords, indices))
    return meshes


def _fusion_transform(coords, occurrence):
    """`coords` (flat x, y, z list, cm) moved by the occurrence's transform to the root
    (Occurrence.transform2, Point3D.transformBy), or None if that fails."""
    import adsk.core
    try:
        matrix = occurrence.transform2
        out = []
        for i in range(0, len(coords), 3):
            point = adsk.core.Point3D.create(coords[i], coords[i + 1], coords[i + 2])
            point.transformBy(matrix)
            out += [point.x, point.y, point.z]
        return out
    except Exception:
        return None


def _fusion_alto(app):
    try:
        return alto_from_orientation(app.preferences.generalPreferences.defaultModelingOrientation)
    except Exception:
        return None


def _fusion_total_mass(design):
    try:
        properties = design.rootComponent.physicalProperties
        return properties.mass, _fusion_point(properties.centerOfMass)
    except Exception:
        return None, None


def _fusion_build(app, design):
    """(robot, objs, warnings) from the active design."""
    warnings = []
    pairs = _fusion_bodies(design)
    bodies = [body for body, _ in pairs]
    level, meshes, fits = choose_level(lambda lv: _fusion_tessellate(bodies, lv))
    if not fits:
        warnings.append("Il robot supera %d triangoli anche alla qualità più bassa." % MAX_TRIANGLES)
    elif "tolleranza" in (level or {}):
        warnings.append("Forme semplificate (tolleranza %.1f mm) per stare sotto %d triangoli."
                        % (level["tolleranza"] * 10, MAX_TRIANGLES))
    parts, objs = [], []
    for (body, chain), (coords, indices) in zip(pairs, meshes):
        path = [occ.name for occ in chain]
        if not indices:
            warnings.append("%s: nessun triangolo, corpo saltato." % " / ".join(path + [body.name]))
            continue
        box = body.boundingBox
        box_min, box_max = _fusion_point(box.minPoint), _fusion_point(box.maxPoint)
        mesh_min, mesh_max = mesh_bounds_cm(coords)
        if not boxes_match(mesh_min, mesh_max, box_min, box_max) and chain:
            # The mesh came in the component's own space: move it with the occurrence.
            moved = _fusion_transform(coords, chain[-1])
            if moved and boxes_match(*mesh_bounds_cm(moved), box_min, box_max):
                coords = moved
                mesh_min, mesh_max = mesh_bounds_cm(coords)
        if not boxes_match(mesh_min, mesh_max, box_min, box_max):
            warnings.append("%s: la forma non coincide con il suo ingombro (posizione da controllare)."
                            % " / ".join(path + [body.name]))
        mass, centre = _fusion_mass(body)
        components = [occ.component for occ in chain]
        parts.append(part_entry(body.name, path, [c.partNumber for c in components],
                                [c.description for c in components], len(parts),
                                _fusion_colour(body), mass, centre, box_min, box_max,
                                triangle_count(indices)))
        objs.append(obj_text(coords, indices))
    warnings += mass_warnings(parts)
    mass, centre = _fusion_total_mass(design)
    document = app.activeDocument.name if app.activeDocument else ""
    robot = robot_document(document, _fusion_alto(app), mass, centre, parts)
    return robot, objs, warnings


def run(context):
    import traceback
    import adsk.core
    import adsk.fusion
    app = adsk.core.Application.get()
    ui = app.userInterface if app else None
    title = "ICARO Sim Export"
    try:
        design = adsk.fusion.Design.cast(app.activeProduct)
        if not design:
            ui.messageBox("Apri il progetto del robot (un design di Fusion) e rilancia lo script.", title)
            return
        if not _fusion_bodies(design):
            ui.messageBox("Nel progetto non c'è nessun corpo visibile da esportare.", title)
            return
        document = app.activeDocument.name if app.activeDocument else "robot"
        dialog = ui.createFileDialog()
        dialog.title = "Salva il robot per ICARO Sim"
        dialog.filter = "ICARO Sim (*.icaro.zip)"
        dialog.initialFilename = save_name(document)
        if dialog.showSave() != adsk.core.DialogResults.DialogOK:
            return
        path = with_extension(dialog.filename)
        robot, objs, warnings = _fusion_build(app, design)
        if not robot["parti"]:
            ui.messageBox("Nessun corpo esportato.\n\n" + "\n".join(warnings), title)
            return
        write_export(path, robot, objs)
        ui.messageBox(summary_text(robot, path, warnings), title)
    except Exception:
        if ui:
            ui.messageBox("Errore durante l'esportazione:\n\n%s" % traceback.format_exc(), title)
