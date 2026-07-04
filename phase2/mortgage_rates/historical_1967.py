"""Annual German housing-loan rate series, 1967-2002 — fills the gap before
the monthly MFI-Zinsstatistik (fetcher.py) begins in 2003.

Source: Deutsche Bundesbank, "Lange Zeitreihen", III. Geld- und Kapitalmarkt,
table 4 ("Einlagen- und Kreditzinssätze deutscher Banken"), column
"Wohnbaukredite an private Haushalte", Stand 05.03.2026. Read directly from
the PDF, not summarized.

Two methodology breaks, per the table's own footnote 5 — this is ONE blended
rate, not broken out by fixation term, and what "the rate" even means changes
twice:
  - 1967 - May 1982: "Kredite mit Zinsvereinbarungen aller Art" — all kinds of
    interest agreements, no term distinction at all.
  - June 1982 - Dec 2002: "Hypothekarkredite zu Festzinsen auf 5 Jahre" — this
    window specifically means 5-year fixed-rate mortgages, not today's mix of
    bands. 1982 itself has no value: the mid-year methodology switch left
    that year's annual figure unpublished.
  - Jan 2003 onward: replaced by the MFI-Zinsstatistik (see fetcher.py) — not
    repeated here to avoid a duplicate, differently-sourced 2003+ series.
"""

from __future__ import annotations

from datetime import date

from phase2.mortgage_rates.models import RatePoint

_ANNUAL_RATES: dict[int, float] = {
    1967: 0.0718, 1968: 0.0705, 1969: 0.0720, 1970: 0.0856, 1971: 0.0850,
    1972: 0.0829, 1973: 0.0989, 1974: 0.1047, 1975: 0.0869, 1976: 0.0784,
    1977: 0.0701, 1978: 0.0642, 1979: 0.0766, 1980: 0.0955, 1981: 0.1106,
    # 1982: no published figure — mid-year methodology switch (see docstring)
    1983: 0.0899, 1984: 0.0887, 1985: 0.0796, 1986: 0.0698, 1987: 0.0659,
    1988: 0.0668, 1989: 0.0794, 1990: 0.0973, 1991: 0.0979, 1992: 0.0935,
    1993: 0.0752, 1994: 0.0761, 1995: 0.0749, 1996: 0.0644, 1997: 0.0590,
    1998: 0.0541, 1999: 0.0514, 2000: 0.0636, 2001: 0.0568, 2002: 0.0553,
}

PRE_MFI_TERM_LABEL = "1967-2002 (blended, methodology varies — see source)"


def get_pre_mfi_history() -> list[RatePoint]:
    """One point per year, 1967-2002. Deliberately not merged with fetcher.py's
    MFI series (2003+): different source, different definition, and the two
    are "only very limitedly comparable" per Bundesbank's own wording."""
    return [
        RatePoint(month=date(year, 1, 1), term_band=PRE_MFI_TERM_LABEL, rate=rate)
        for year, rate in sorted(_ANNUAL_RATES.items())
    ]
