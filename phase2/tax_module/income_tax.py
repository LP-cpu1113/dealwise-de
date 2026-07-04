"""German progressive income tax (Grundtarif), §32a EStG, 2026 assessment year.

Coefficients quoted verbatim from the law text (gesetze-im-internet.de/estg/__32a.html):
  - bis 12 348 Euro: 0
  - 12 349 - 17 799 Euro:  (914,51 * y + 1 400) * y
  - 17 800 - 69 878 Euro:  (173,10 * z + 2 397) * z + 1 034,87
  - 69 879 - 277 825 Euro: 0,42 * x - 11 135,63
  - ab 277 826 Euro:       0,45 * x - 19 470,38
where x = zvE (rounded down to a full Euro), y = (x - 12348) / 10000,
z = (x - 17799) / 10000.

This is Grundtarif (single-assessment) only. Married couples filing jointly
(Zusammenveranlagung) get Splittingtarif — apply Grundtarif to half the
combined zvE, then double the result (income_tax_splitting below).

Everything here operates on zvE (zu versteuerndes Einkommen — taxable income
after deductions), not gross salary. This module's own caller (projection.py)
uses gross annual income as a stand-in for zvE, which is a simplification —
it ignores the Werbungskostenpauschale, Sonderausgaben, etc. that would
normally reduce zvE below gross income. Documented there, not fixed here.
"""

from __future__ import annotations

_GRUNDFREIBETRAG = 12348
_ZONE2_END = 17799
_ZONE3_END = 69878
_ZONE4_END = 277825


def income_tax_grundtarif(zve: float) -> float:
    """Tarifliche Einkommensteuer for a single taxpayer, in euros."""
    x = float(int(zve))  # "auf einen vollen Euro-Betrag abgerundet"
    if x <= _GRUNDFREIBETRAG:
        return 0.0
    if x <= _ZONE2_END:
        y = (x - _GRUNDFREIBETRAG) / 10000
        return (914.51 * y + 1400) * y
    if x <= _ZONE3_END:
        z = (x - _ZONE2_END) / 10000
        return (173.10 * z + 2397) * z + 1034.87
    if x <= _ZONE4_END:
        return 0.42 * x - 11135.63
    return 0.45 * x - 19470.38


def income_tax_splitting(combined_zve: float) -> float:
    """Ehegattensplitting: Grundtarif on half the combined zvE, doubled."""
    return 2 * income_tax_grundtarif(combined_zve / 2)


def marginal_tax_rate(zve: float, splitting: bool = False) -> float:
    """The Grenzsteuersatz at zvE: the tax rate on the next euro earned (or,
    equivalently, the fraction of the next euro of deductible loss that
    comes back as a tax saving). Splitting halves the effective zvE per
    person before looking up the marginal rate, since that's the income
    level the progressive formula actually sees."""
    x = zve / 2 if splitting else zve
    if x <= _GRUNDFREIBETRAG:
        return 0.0
    if x <= _ZONE2_END:
        y = (x - _GRUNDFREIBETRAG) / 10000
        return (1829.02 * y + 1400) / 10000
    if x <= _ZONE3_END:
        z = (x - _ZONE2_END) / 10000
        return (346.20 * z + 2397) / 10000
    if x <= _ZONE4_END:
        return 0.42
    return 0.45
