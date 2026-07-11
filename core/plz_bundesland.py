"""Maps a German postal code (PLZ) to its Bundesland, so Step 2 doesn't need
to ask the user to pick one manually when a listing's location already
gives a postal code.

Ranges sourced from cebus.net/de/plz-bundesland.htm, keyed to match the
exact Bundesland names already used in config.settings.GRUNDERWERBSTEUER_RATES.
Postal codes aren't a perfectly clean partition of the 16 states — a
handful of small border towns' ranges overlap between neighboring states —
so this is a best-effort lookup (first matching range wins), not a legal
register. Good enough to skip asking the user in the common case; the
Bundesland selector in pages/2_Object_Check.py still lets them override it.
"""

from __future__ import annotations

# (start, end, bundesland) — checked in order, first match wins.
_PLZ_RANGES: list[tuple[int, int, str]] = [
    # Baden-Württemberg
    (68001, 68312, "Baden-Württemberg"), (68520, 68549, "Baden-Württemberg"),
    (68701, 69234, "Baden-Württemberg"), (69240, 69429, "Baden-Württemberg"),
    (69435, 69469, "Baden-Württemberg"), (69489, 69502, "Baden-Württemberg"),
    (70001, 74592, "Baden-Württemberg"), (74594, 76709, "Baden-Württemberg"),
    (77601, 79879, "Baden-Württemberg"), (88001, 88099, "Baden-Württemberg"),
    (88181, 89079, "Baden-Württemberg"), (89501, 89619, "Baden-Württemberg"),
    (97861, 97877, "Baden-Württemberg"), (97893, 97896, "Baden-Württemberg"),
    (97911, 97999, "Baden-Württemberg"),
    # Bayern
    (63701, 63774, "Bayern"), (63776, 63928, "Bayern"), (63930, 63939, "Bayern"),
    (80001, 87490, "Bayern"), (87493, 87561, "Bayern"), (87571, 87789, "Bayern"),
    (88101, 88179, "Bayern"), (89201, 89449, "Bayern"), (90001, 96489, "Bayern"),
    (97001, 97859, "Bayern"), (97888, 97892, "Bayern"), (97901, 97909, "Bayern"),
    # Berlin
    (10001, 14330, "Berlin"),
    # Brandenburg
    (1941, 1998, "Brandenburg"), (3001, 3253, "Brandenburg"), (4891, 4938, "Brandenburg"),
    (14401, 14715, "Brandenburg"), (14723, 16949, "Brandenburg"), (17258, 17337, "Brandenburg"),
    (19307, 19357, "Brandenburg"),
    # Bremen
    (27501, 27580, "Bremen"), (28001, 28779, "Bremen"),
    # Hamburg
    (20001, 21037, "Hamburg"), (21039, 21170, "Hamburg"), (22001, 22786, "Hamburg"),
    (27499, 27499, "Hamburg"),
    # Hessen
    (34001, 34399, "Hessen"), (34441, 36399, "Hessen"), (37194, 37195, "Hessen"),
    (37201, 37299, "Hessen"), (55240, 55252, "Hessen"), (60001, 63699, "Hessen"),
    (64201, 65936, "Hessen"), (68501, 68519, "Hessen"), (68601, 68649, "Hessen"),
    (69235, 69239, "Hessen"), (69430, 69431, "Hessen"), (69479, 69488, "Hessen"),
    (69503, 69518, "Hessen"),
    # Mecklenburg-Vorpommern
    (17001, 17256, "Mecklenburg-Vorpommern"), (17301, 17331, "Mecklenburg-Vorpommern"),
    (17337, 19260, "Mecklenburg-Vorpommern"), (19273, 19306, "Mecklenburg-Vorpommern"),
    (19357, 19417, "Mecklenburg-Vorpommern"), (23921, 23999, "Mecklenburg-Vorpommern"),
    # Niedersachsen
    (19271, 19273, "Niedersachsen"), (21202, 21449, "Niedersachsen"), (21601, 21789, "Niedersachsen"),
    (26001, 27478, "Niedersachsen"), (27607, 27809, "Niedersachsen"), (28784, 29399, "Niedersachsen"),
    (30001, 31330, "Niedersachsen"),  # Hannover — missing from the source range table, added directly
    (31331, 34353, "Niedersachsen"), (37001, 37199, "Niedersachsen"), (37401, 37691, "Niedersachsen"),
    (37697, 38479, "Niedersachsen"), (38501, 38729, "Niedersachsen"), (48442, 48531, "Niedersachsen"),
    (49001, 49459, "Niedersachsen"), (49551, 49849, "Niedersachsen"),
    # NRW
    (32001, 33829, "NRW"), (34401, 34439, "NRW"), (37651, 37696, "NRW"), (40001, 48432, "NRW"),
    (48466, 48739, "NRW"), (49461, 49549, "NRW"), (50101, 53359, "NRW"), (53581, 53949, "NRW"),
    (57001, 57489, "NRW"), (58001, 59969, "NRW"),
    # Rheinland-Pfalz
    (53401, 53619, "Rheinland-Pfalz"), (54181, 55239, "Rheinland-Pfalz"), (55253, 56869, "Rheinland-Pfalz"),
    (57501, 57648, "Rheinland-Pfalz"), (65558, 65629, "Rheinland-Pfalz"), (66461, 66509, "Rheinland-Pfalz"),
    (66841, 67829, "Rheinland-Pfalz"), (76711, 76891, "Rheinland-Pfalz"),
    # Saarland
    (66001, 66459, "Saarland"), (66511, 66839, "Saarland"),
    # Sachsen
    (1001, 1936, "Sachsen"), (2601, 2999, "Sachsen"), (4001, 4579, "Sachsen"), (4641, 4889, "Sachsen"),
    (7982, 7989, "Sachsen"), (8001, 9669, "Sachsen"),
    # Sachsen-Anhalt
    (6001, 6548, "Sachsen-Anhalt"), (6601, 6928, "Sachsen-Anhalt"), (29401, 29416, "Sachsen-Anhalt"),
    (38481, 38489, "Sachsen-Anhalt"), (38801, 39649, "Sachsen-Anhalt"),
    # Schleswig-Holstein
    (21451, 21529, "Schleswig-Holstein"), (22801, 23919, "Schleswig-Holstein"),
    (24001, 25999, "Schleswig-Holstein"), (27483, 27498, "Schleswig-Holstein"),
    # Thüringen
    (4581, 4639, "Thüringen"), (6551, 6578, "Thüringen"), (7301, 7980, "Thüringen"),
    (36401, 36469, "Thüringen"), (37301, 37359, "Thüringen"), (96501, 96529, "Thüringen"),
    (98501, 99998, "Thüringen"),
]


def bundesland_from_plz(plz: str) -> str | None:
    """Best-effort Bundesland lookup from a 5-digit PLZ. None if the PLZ
    isn't a valid 5-digit number or falls in a gap this table doesn't cover."""
    if not plz.isdigit() or len(plz) != 5:
        return None
    code = int(plz)
    for start, end, bundesland in _PLZ_RANGES:
        if start <= code <= end:
            return bundesland
    return None
