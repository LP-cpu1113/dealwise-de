"""One-off script to build phase2/rent_model/data/training_data.csv from
real, current Kleinanzeigen rental listings across a spread of German
cities/Bundesländer — the training set for the hedonic rent regression
(model.py). Not run automatically; rerun manually to refresh the dataset:

    python -m phase2.rent_model.collect_training_data
"""

from __future__ import annotations

import csv
import time
from datetime import datetime, timezone
from pathlib import Path

from scraping.parser import (
    _BALCONY_KEYWORDS,
    _ELEVATOR_KEYWORDS,
    _KITCHEN_KEYWORDS,
    _mentions_any,
    parse_energy_class,
    parse_last_renovated_year,
)
from phase2.rent_model.geo_distance import distance_from_city_center_km
from scraping.rent_comps import fetch_raw_comps

# One city per Bundesland where feasible, matching config.settings'
# AVG_RENT_PER_SQM_BY_BUNDESLAND regions — spread across price tiers from
# expensive (Munich, Hamburg) to cheap (Sachsen-Anhalt) so the model sees
# real variation, not just one market. All 16 Bundesländer are now covered
# (Brandenburg/Mecklenburg-Vorpommern/Saarland/Thüringen added) — previously
# only 12 were.
#
# Berlin and Hamburg each get more than one postal code (real districts of
# the SAME city) — a single postal code can't capture intra-city variation.
# Every other Bundesland here has several DIFFERENT, unrelated standalone
# cities instead (e.g. Bayern: München/Nürnberg/Augsburg/Regensburg) — there
# is no meaningful "distance between cities" for those, so each is its own
# reference point. distance_from_center_km is computed per-plz at collection
# time (see geo_distance.py) rather than hand-typed: 0.0 unless the plz is a
# listed district of Berlin or Hamburg specifically.
_LOCATIONS = [
    ("10115", "Berlin"),    # Mitte
    ("10405", "Berlin"),    # Prenzlauer Berg (Pankow)
    ("12043", "Berlin"),    # Neukölln
    ("10585", "Berlin"),    # Charlottenburg (Charlottenburg-Wilmersdorf)
    ("12679", "Berlin"),    # Marzahn (Marzahn-Hellersdorf)
    ("10247", "Berlin"),    # Friedrichshain (Friedrichshain-Kreuzberg)
    ("13597", "Berlin"),    # Spandau
    ("12165", "Berlin"),    # Steglitz (Steglitz-Zehlendorf)
    ("12101", "Berlin"),    # Tempelhof (Tempelhof-Schöneberg)
    ("12435", "Berlin"),    # Treptow (Treptow-Köpenick)
    ("10315", "Berlin"),    # Lichtenberg
    ("13403", "Berlin"),    # Reinickendorf
    # All 12 official Berlin Bezirke now represented (one postal code each).
    ("80331", "Bayern"),               # München
    ("90402", "Bayern"),               # Nürnberg
    ("86150", "Bayern"),               # Augsburg
    ("93047", "Bayern"),               # Regensburg
    ("20095", "Hamburg"),
    ("21073", "Hamburg"),              # Harburg
    ("50667", "NRW"),                  # Köln
    ("40213", "NRW"),                  # Düsseldorf
    ("44135", "NRW"),                  # Dortmund
    ("45127", "NRW"),                  # Essen
    ("47051", "NRW"),                  # Duisburg
    ("60311", "Hessen"),               # Frankfurt am Main
    ("65183", "Hessen"),               # Wiesbaden
    ("34117", "Hessen"),               # Kassel
    ("70173", "Baden-Württemberg"),    # Stuttgart
    ("68159", "Baden-Württemberg"),    # Mannheim
    ("76133", "Baden-Württemberg"),    # Karlsruhe
    ("79098", "Baden-Württemberg"),    # Freiburg
    ("04109", "Sachsen"),              # Leipzig
    ("01067", "Sachsen"),              # Dresden
    ("09111", "Sachsen"),              # Chemnitz
    ("30159", "Niedersachsen"),        # Hannover
    ("38100", "Niedersachsen"),        # Braunschweig
    ("26122", "Niedersachsen"),        # Oldenburg
    ("28195", "Bremen"),
    ("27568", "Bremen"),               # Bremerhaven
    ("24103", "Schleswig-Holstein"),   # Kiel
    ("23552", "Schleswig-Holstein"),   # Lübeck
    ("55116", "Rheinland-Pfalz"),      # Mainz
    ("67059", "Rheinland-Pfalz"),      # Ludwigshafen
    ("56068", "Rheinland-Pfalz"),      # Koblenz
    ("06108", "Sachsen-Anhalt"),       # Halle (Saale)
    ("39104", "Sachsen-Anhalt"),       # Magdeburg
    ("14467", "Brandenburg"),          # Potsdam
    ("03046", "Brandenburg"),          # Cottbus
    ("18055", "Mecklenburg-Vorpommern"),  # Rostock
    ("19053", "Mecklenburg-Vorpommern"),  # Schwerin
    ("66111", "Saarland"),             # Saarbrücken
    ("99084", "Thüringen"),            # Erfurt
    ("07743", "Thüringen"),            # Jena
    # Second batch — more standalone cities per Bundesland, same reasoning
    # (each its own reference point, no shared "center" between them).
    ("97070", "Bayern"),               # Würzburg
    ("95444", "Bayern"),               # Bayreuth
    ("22765", "Hamburg"),              # Altona (another real Hamburg district)
    ("48143", "NRW"),                  # Münster
    ("33602", "NRW"),                  # Bielefeld
    ("42103", "NRW"),                  # Wuppertal
    ("35037", "Hessen"),               # Marburg
    ("64283", "Hessen"),               # Darmstadt
    ("89073", "Baden-Württemberg"),    # Ulm
    ("69117", "Baden-Württemberg"),    # Heidelberg
    ("78462", "Baden-Württemberg"),    # Konstanz
    ("02625", "Sachsen"),              # Bautzen
    ("08056", "Sachsen"),              # Zwickau
    ("31134", "Niedersachsen"),        # Hildesheim
    ("49074", "Niedersachsen"),        # Osnabrück
    ("21335", "Niedersachsen"),        # Lüneburg
    ("25335", "Schleswig-Holstein"),   # Elmshorn
    ("24937", "Schleswig-Holstein"),   # Flensburg
    ("54290", "Rheinland-Pfalz"),      # Trier
    ("67655", "Rheinland-Pfalz"),      # Kaiserslautern
    ("38820", "Sachsen-Anhalt"),       # Halberstadt
    ("06844", "Sachsen-Anhalt"),       # Dessau-Roßlau
    ("15230", "Brandenburg"),          # Frankfurt (Oder)
    ("14776", "Brandenburg"),          # Brandenburg an der Havel
    ("17033", "Mecklenburg-Vorpommern"),  # Neubrandenburg
    ("17489", "Mecklenburg-Vorpommern"),  # Greifswald
    ("66424", "Saarland"),             # Homburg
    ("66740", "Saarland"),             # Saarlouis
    ("98617", "Thüringen"),            # Meiningen
    ("07545", "Thüringen"),            # Gera
    # Third batch — 195 randomly sampled real postal codes (plzTeam/web-snippets'
    # zuordnung_plz_ort.csv, github.com/plzTeam/web-snippets), stratified
    # roughly by Bundesland size, seeking real scale (~270 locations total)
    # rather than more hand-picked cities.
    ("41569", "NRW"),  # Rommerskirchen
    ("45473", "NRW"),  # Mülheim an der Ruhr
    ("53229", "NRW"),  # Bonn
    ("47229", "NRW"),  # Duisburg
    ("53940", "NRW"),  # Hellenthal
    ("52391", "NRW"),  # Vettweiß
    ("47509", "NRW"),  # Rheurdt
    ("41812", "NRW"),  # Erkelenz
    ("33397", "NRW"),  # Rietberg
    ("47877", "NRW"),  # Willich
    ("47443", "NRW"),  # Moers
    ("45899", "NRW"),  # Gelsenkirchen
    ("58769", "NRW"),  # Nachrodt-Wiblingwerde
    ("59071", "NRW"),  # Hamm
    ("42653", "NRW"),  # Solingen
    ("47139", "NRW"),  # Duisburg
    ("50677", "NRW"),  # Köln
    ("50769", "NRW"),  # Köln
    ("58730", "NRW"),  # Fröndenberg/Ruhr
    ("45964", "NRW"),  # Gladbeck
    ("44651", "NRW"),  # Herne
    ("32469", "NRW"),  # Petershagen
    ("57234", "NRW"),  # Wilnsdorf
    ("48485", "NRW"),  # Neuenkirchen
    ("42289", "NRW"),  # Wuppertal
    ("88149", "Bayern"),  # Nonnenhorn
    ("97256", "Bayern"),  # Geroldshausen
    ("90455", "Bayern"),  # Nürnberg
    ("87616", "Bayern"),  # Marktoberdorf
    ("83544", "Bayern"),  # Albaching
    ("97340", "Bayern"),  # Marktbreit
    ("91719", "Bayern"),  # Heidenheim
    ("91058", "Bayern"),  # Erlangen
    ("92546", "Bayern"),  # Schmidgaden
    ("97204", "Bayern"),  # Höchberg
    ("83708", "Bayern"),  # Kreuth
    ("87660", "Bayern"),  # Irsee
    ("83334", "Bayern"),  # Inzell
    ("63825", "Bayern"),  # Blankenbach
    ("89438", "Bayern"),  # Holzheim
    ("94051", "Bayern"),  # Hauzenberg
    ("91522", "Bayern"),  # Ansbach
    ("91734", "Bayern"),  # Mitteleschenbach
    ("89429", "Bayern"),  # Bachhagel
    ("93191", "Bayern"),  # Rettenbach
    ("85250", "Bayern"),  # Altomünster
    ("90616", "Bayern"),  # Neuhof a.d.Zenn
    ("83355", "Bayern"),  # Grabenstätt
    ("96132", "Bayern"),  # Schlüsselfeld
    ("97215", "Bayern"),  # Simmershofen
    ("74223", "Baden-Württemberg"),  # Flein
    ("72517", "Baden-Württemberg"),  # Sigmaringendorf
    ("74939", "Baden-Württemberg"),  # Zuzenhausen
    ("77776", "Baden-Württemberg"),  # Bad Rippoldsau-Schapbach
    ("68789", "Baden-Württemberg"),  # St. Leon-Rot
    ("88518", "Baden-Württemberg"),  # Herbertingen
    ("75056", "Baden-Württemberg"),  # Sulzfeld
    ("71701", "Baden-Württemberg"),  # Schwieberdingen
    ("79362", "Baden-Württemberg"),  # Forchheim
    ("75391", "Baden-Württemberg"),  # Gechingen
    ("73072", "Baden-Württemberg"),  # Donzdorf
    ("78647", "Baden-Württemberg"),  # Trossingen
    ("78669", "Baden-Württemberg"),  # Wellendingen
    ("72525", "Baden-Württemberg"),  # Münsingen
    ("71735", "Baden-Württemberg"),  # Eberdingen
    ("78086", "Baden-Württemberg"),  # Brigachtal
    ("79346", "Baden-Württemberg"),  # Endingen
    ("78054", "Baden-Württemberg"),  # Villingen-Schwenningen
    ("79276", "Baden-Württemberg"),  # Reute
    ("68305", "Baden-Württemberg"),  # Mannheim
    ("49637", "Niedersachsen"),  # Menslage
    ("49635", "Niedersachsen"),  # Badbergen
    ("27313", "Niedersachsen"),  # Dörverden
    ("38530", "Niedersachsen"),  # Didderse
    ("29351", "Niedersachsen"),  # Eldingen
    ("49457", "Niedersachsen"),  # Drebber
    ("49082", "Niedersachsen"),  # Osnabrück
    ("30449", "Niedersachsen"),  # Hannover
    ("37640", "Niedersachsen"),  # Golmbach
    ("38124", "Niedersachsen"),  # Braunschweig
    ("37154", "Niedersachsen"),  # Northeim
    ("31089", "Niedersachsen"),  # Duingen
    ("49661", "Niedersachsen"),  # Cloppenburg
    ("29482", "Niedersachsen"),  # Küsten
    ("29227", "Niedersachsen"),  # Celle
    ("21698", "Niedersachsen"),  # Bargstedt
    ("28857", "Niedersachsen"),  # Syke
    ("21266", "Niedersachsen"),  # Jesteburg
    ("69483", "Hessen"),  # Wald-Michelbach
    ("64285", "Hessen"),  # Darmstadt
    ("35794", "Hessen"),  # Mengerskirchen
    ("35683", "Hessen"),  # Dillenburg
    ("36391", "Hessen"),  # Sinntal
    ("64293", "Hessen"),  # Darmstadt
    ("55252", "Hessen"),  # Wiesbaden
    ("36119", "Hessen"),  # Neuhof
    ("35686", "Hessen"),  # Dillenburg
    ("36217", "Hessen"),  # Ronshausen
    ("64665", "Hessen"),  # Alsbach-Hähnlein
    ("64646", "Hessen"),  # Heppenheim
    ("36269", "Hessen"),  # Philippsthal
    ("64289", "Hessen"),  # Darmstadt
    ("65321", "Hessen"),  # Heidenrod
    ("09399", "Sachsen"),  # Niederwürschnitz
    ("08228", "Sachsen"),  # Rodewisch
    ("08141", "Sachsen"),  # Reinsdorf
    ("09423", "Sachsen"),  # Gelenau/Erzgebirge
    ("09119", "Sachsen"),  # Chemnitz
    ("01069", "Sachsen"),  # Dresden
    ("08340", "Sachsen"),  # Schwarzenberg/Erzgebirge
    ("04720", "Sachsen"),  # Döbeln
    ("02997", "Sachsen"),  # Wittichenau - Kulow
    ("09468", "Sachsen"),  # Geyer
    ("09484", "Sachsen"),  # Oberwiesenthal
    ("08134", "Sachsen"),  # Langenweißbach
    ("66501", "Rheinland-Pfalz"),  # Großbundenbach
    ("53557", "Rheinland-Pfalz"),  # Bad Hönningen
    ("67590", "Rheinland-Pfalz"),  # Monsheim
    ("54317", "Rheinland-Pfalz"),  # Farschweiler
    ("54429", "Rheinland-Pfalz"),  # Heddert
    ("67378", "Rheinland-Pfalz"),  # Zeiskam
    ("54687", "Rheinland-Pfalz"),  # Arzfeld
    ("76887", "Rheinland-Pfalz"),  # Bad Bergzabern
    ("67273", "Rheinland-Pfalz"),  # Bobenheim am Berg
    ("56337", "Rheinland-Pfalz"),  # Arzbach
    ("54576", "Rheinland-Pfalz"),  # Dohm-Lammersdorf
    ("55583", "Rheinland-Pfalz"),  # Bad Kreuznach
    ("10439", "Berlin"),  # Berlin
    ("10785", "Berlin"),  # Berlin
    ("13581", "Berlin"),  # Berlin
    ("12623", "Berlin"),  # Berlin
    ("13439", "Berlin"),  # Berlin
    ("24143", "Schleswig-Holstein"),  # Kiel
    ("24969", "Schleswig-Holstein"),  # Großenwiehe
    ("25575", "Schleswig-Holstein"),  # Beringstedt
    ("23556", "Schleswig-Holstein"),  # Lübeck
    ("23738", "Schleswig-Holstein"),  # Beschendorf
    ("25881", "Schleswig-Holstein"),  # Tating
    ("24783", "Schleswig-Holstein"),  # Osterrönfeld
    ("22851", "Schleswig-Holstein"),  # Norderstedt
    ("24109", "Schleswig-Holstein"),  # Kiel
    ("25794", "Schleswig-Holstein"),  # Dörpling
    ("16269", "Brandenburg"),  # Bliesdorf
    ("15834", "Brandenburg"),  # Rangsdorf
    ("14662", "Brandenburg"),  # Friesack
    ("04938", "Brandenburg"),  # Uebigau-Wahrenbrück
    ("15864", "Brandenburg"),  # Diensdorf-Radlow
    ("16827", "Brandenburg"),  # Neuruppin
    ("15377", "Brandenburg"),  # Buckow
    ("12529", "Brandenburg"),  # Schönefeld
    ("16259", "Brandenburg"),  # Bad Freienwalde (Oder)
    ("14513", "Brandenburg"),  # Teltow
    ("39118", "Sachsen-Anhalt"),  # Magdeburg
    ("39319", "Sachsen-Anhalt"),  # Jerichow
    ("06456", "Sachsen-Anhalt"),  # Arnstein
    ("39649", "Sachsen-Anhalt"),  # Gardelegen
    ("38855", "Sachsen-Anhalt"),  # Nordharz
    ("39590", "Sachsen-Anhalt"),  # Tangermünde
    ("06333", "Sachsen-Anhalt"),  # Falkenstein/Harz
    ("29413", "Sachsen-Anhalt"),  # Dähre
    ("06231", "Sachsen-Anhalt"),  # Bad Dürrenberg
    ("06796", "Sachsen-Anhalt"),  # Sandersdorf-Brehna
    ("99087", "Thüringen"),  # Erfurt
    ("07343", "Thüringen"),  # Wurzbach
    ("99610", "Thüringen"),  # Großbrembach
    ("99974", "Thüringen"),  # Mühlhausen
    ("99189", "Thüringen"),  # Andisleben
    ("98704", "Thüringen"),  # Ilmenau
    ("99885", "Thüringen"),  # Luisenthal
    ("37359", "Thüringen"),  # Büttstedt
    ("99830", "Thüringen"),  # Treffurt
    ("99198", "Thüringen"),  # Großmölsen
    ("18374", "Mecklenburg-Vorpommern"),  # Zingst
    ("17159", "Mecklenburg-Vorpommern"),  # Dargun
    ("19306", "Mecklenburg-Vorpommern"),  # Blievenstorf
    ("17329", "Mecklenburg-Vorpommern"),  # Krackow
    ("18057", "Mecklenburg-Vorpommern"),  # Rostock
    ("17166", "Mecklenburg-Vorpommern"),  # Alt Sührkow
    ("19217", "Mecklenburg-Vorpommern"),  # Carlow
    ("19370", "Mecklenburg-Vorpommern"),  # Parchim
    ("22525", "Hamburg"),  # Hamburg
    ("22457", "Hamburg"),  # Hamburg
    ("22417", "Hamburg"),  # Hamburg
    ("22769", "Hamburg"),  # Hamburg
    ("21149", "Hamburg"),  # Hamburg
    ("66578", "Saarland"),  # Schiffweiler
    ("66687", "Saarland"),  # Wadern
    ("66701", "Saarland"),  # Beckingen
    ("66128", "Saarland"),  # Saarbrücken
    ("66806", "Saarland"),  # Ensdorf/Saar
    ("66787", "Saarland"),  # Wadgassen
    ("27572", "Bremen"),  # Bremerhaven
    ("27578", "Bremen"),  # Bremerhaven
    ("28205", "Bremen"),  # Bremen
    ("28239", "Bremen"),  # Bremen
]

# How many search-result pages to fetch per location (~25 cards/page,
# confirmed against a live page before this was added). 10 pages = up to
# ~250 listings per location if that many exist; fetch_raw_comps stops
# early once a page comes back empty, so a smaller market isn't padded
# with repeat requests for pages that don't exist.
_MAX_PAGES_PER_LOCATION = 10

_OUTPUT_PATH = Path(__file__).parent / "data" / "training_data.csv"

_FIELDNAMES = [
    "plz", "bundesland", "distance_from_center_km", "price", "area_sqm", "rooms", "era",
    "energy_class", "last_renovated_year", "has_balcony", "has_elevator", "has_fitted_kitchen",
    "raw_text", "scraped_at",
]


def collect() -> None:
    rows = []
    scraped_at = datetime.now(timezone.utc).isoformat()
    for plz, bundesland in _LOCATIONS:
        distance_km = distance_from_city_center_km(plz, bundesland)
        print(f"Scraping {plz} ({bundesland}, {distance_km}km from center)...")
        comps = fetch_raw_comps(plz, max_pages=_MAX_PAGES_PER_LOCATION)
        if comps is None:
            print("  failed, skipping")
            continue
        print(f"  {len(comps)} raw listings")
        for price, area, rooms, era, raw_text in comps:
            if area <= 0:
                continue
            rows.append(
                {
                    "plz": plz,
                    "bundesland": bundesland,
                    "distance_from_center_km": distance_km,
                    "price": price,
                    "area_sqm": area,
                    "rooms": rooms if rooms is not None else "",
                    "era": era if era is not None else "",
                    "energy_class": parse_energy_class(raw_text) or "",
                    "last_renovated_year": parse_last_renovated_year(raw_text) or "",
                    "has_balcony": _mentions_any(raw_text, _BALCONY_KEYWORDS),
                    "has_elevator": _mentions_any(raw_text, _ELEVATOR_KEYWORDS),
                    "has_fitted_kitchen": _mentions_any(raw_text, _KITCHEN_KEYWORDS),
                    "raw_text": raw_text.replace("\n", " ").strip(),
                    "scraped_at": scraped_at,
                }
            )
        time.sleep(2)  # respectful gap between requests, same spirit as bank_comparison's scraper

    _OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _OUTPUT_PATH.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {_OUTPUT_PATH}")


if __name__ == "__main__":
    collect()
