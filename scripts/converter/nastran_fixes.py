"""Fill the gaps pre-processors leave in Nastran decks, for MYSTRAN and CalculiX alike.

Decks written by pre-processors for a later step often carry the
mesh and properties but no solution (no SOL / case control) and properties
that point to materials which are not in the file. Without both, no solver
runs. These helpers make the deck runnable and say exactly what was added:

  missing_materials()  material ids used by properties but not defined
  placeholder_mat1()   a MAT1 card (steel) for such an id, marked as placeholder
  plan_solution()      SOL and case control from what the bulk data holds
"""

from decks import Card

LOAD_CARDS = ("FORCE", "FORCE1", "FORCE2", "MOMENT", "MOMENT1", "MOMENT2", "PLOAD", "PLOAD1", "PLOAD2",
              "PLOAD4", "GRAV", "RFORCE", "SLOAD")
# property card -> positions of its material ids (fields[0] is the property id)
PROPERTY_MIDS = {"PSHELL": (1, 3, 5), "PSOLID": (1,), "PBAR": (1,), "PBARL": (1,), "PBEAM": (1,), "PBEAML": (1,),
                 "PROD": (1,), "PSHEAR": (1,), "PTUBE": (1,)}
MATERIAL_CARDS = ("MAT1", "MAT2", "MAT8", "MAT9")
# placeholder steel in mm, tonne, s (N, MPa): the unit system most FE decks use
STEEL = {"E": 210000.0, "NU": 0.3, "RHO": 7.85e-9}
DEFAULT_MODES = 10
NEW_EIGRL_ID = 900


def missing_materials(cards):
    defined = {c.int(0) for c in cards if c.name in MATERIAL_CARDS}
    used = set()
    for c in cards:
        for pos in PROPERTY_MIDS.get(c.name, ()):
            mid = c.int(pos, 0)
            if mid > 0:
                used.add(mid)
    return sorted(used - defined)


def real(x):
    """Nastran real field: MYSTRAN refuses reals without a decimal point (210000 -> 210000.)."""
    text = "%.6g" % x
    if "." in text:
        return text
    mantissa, e, exponent = text.partition("e")
    return mantissa + "." + (e + exponent if e else "")


def placeholder_mat1(mid):
    """(Card for the CalculiX route, bulk data text for the MYSTRAN route)"""
    fields = [str(mid), real(STEEL["E"]), "", real(STEEL["NU"]), real(STEEL["RHO"])]
    text = "$ PLACEHOLDER material (steel, mm-t-s): replace with the real values\n" \
           "MAT1,%s,%s,,%s,%s\n" % (fields[0], fields[1], fields[3], fields[4])
    return Card("MAT1", fields, 0), text


def set_ids(cards, names):
    return sorted({c.int(0) for c in cards if c.name in names and c.int(0, 0) > 0})


def plan_solution(cards):
    """(sol, case control lines, extra bulk text, note) for a deck without SOL.

    With loads: linear statics, one subcase per load set (LOAD combinations first).
    Without loads: normal modes, with the deck's EIGRL or a new one for 10 modes.
    The deck's single SPC set (or SPCADD) is used in every subcase."""
    spcs = set_ids(cards, ("SPCADD",)) or set_ids(cards, ("SPC", "SPC1"))
    spc = ["  SPC = %d" % spcs[0]] if len(spcs) == 1 else []
    note_spc = "" if len(spcs) <= 1 else " The deck has %d SPC sets; none was chosen, add SPC = to each subcase." % len(spcs)
    loads = set_ids(cards, ("LOAD",)) or set_ids(cards, LOAD_CARDS)
    if loads:
        case = []
        for n, sid in enumerate(loads, 1):
            case += ["SUBCASE %d" % n] + spc + ["  LOAD = %d" % sid]
        case += ["DISPLACEMENT = ALL", "STRESS = ALL", "SPCFORCE = ALL"]
        return "101", case, "", ("No SOL statement: set up as linear statics (SOL 101), one subcase per load set "
                                 "(%s).%s" % (", ".join(map(str, loads)), note_spc))
    eig = set_ids(cards, ("EIGRL", "EIGR"))
    method = eig[0] if eig else NEW_EIGRL_ID
    extra = "" if eig else "$ added by SolverBridge: first %d normal modes\nEIGRL,%d,,,%d\n" % (
        DEFAULT_MODES, NEW_EIGRL_ID, DEFAULT_MODES)
    case = ["SUBCASE 1"] + spc + ["  METHOD = %d" % method, "DISPLACEMENT = ALL"]
    return "103", case, extra, ("No SOL statement and no loads: set up as normal modes (SOL 103, %s). Change it if "
                                "the deck was meant for another analysis.%s"
                                % ("EIGRL %d" % method if eig else "first %d modes" % DEFAULT_MODES, note_spc))
