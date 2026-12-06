"""
Haalt alle adressen van een woonplaats (standaard: Zwolle) op via de PDOK BAG WFS
en koppelt elk adres aan een CBS-wijk en -buurt. Resultaat: een Excel-checklist die
je in Google Sheets importeert (tabblad "Master_Sheet").

Vervangt het XML-parsing script uit de originele handleiding: geen download van het
landelijke BAG-extract nodig, en de data is altijd actueel.

Gebruik:
    python fetch_adressen.py                     # -> Adressen_Checklist_Zwolle.xlsx
    python fetch_adressen.py --woonplaats Kampen --output kampen.xlsx
"""
import argparse
import re
import sys
import time

import pandas as pd
import requests

# ----------------------------
# 1. Instellingen
# ----------------------------
WOONPLAATS = "Zwolle"
GEMEENTE = "Zwolle"  # voor de CBS wijk-/buurtindeling
CBS_JAAR = 2025
OUTPUT_XLSX = "Adressen_Checklist_Zwolle.xlsx"

# Statussen die we NIET meenemen (nog niet gebouwd, gesloopt of foutief).
UITGESLOTEN_STATUS = {
    "Verblijfsobject gevormd",
    "Niet gerealiseerd verblijfsobject",
    "Verblijfsobject ingetrokken",
    "Verblijfsobject ten onrechte opgevoerd",
}
# Alleen woningen: verblijfsobjecten waarvan het gebruiksdoel 'woonfunctie' bevat
# (ook gemengd, bv. 'winkelfunctie,woonfunctie'). Zet op False voor alle adressen.
ALLEEN_WONINGEN = True

BAG_WFS = "https://service.pdok.nl/lv/bag/wfs/v2_0"
CBS_API = f"https://api.pdok.nl/cbs/wijken-en-buurten-{CBS_JAAR}/ogc/v1/collections"
PAGE_SIZE = 1000

session = requests.Session()
session.headers["User-Agent"] = "wijkkaart-adressen/1.0"


def get(url, **kw):
    """GET met een paar herhaalpogingen (PDOK geeft af en toe een time-out)."""
    for poging in range(5):
        try:
            r = session.get(url, timeout=60, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if poging == 4:
                raise
            wacht = 2 ** poging
            print(f"   ! {e} — opnieuw over {wacht}s", file=sys.stderr)
            time.sleep(wacht)


# ----------------------------
# 2. BAG-adressen ophalen
# ----------------------------
def fetch_verblijfsobjecten(woonplaats):
    """Keyset-paginering: PDOK staat geen startIndex boven 50.000 toe, dus we vragen
    steeds de volgende 1000 op met identificatie > de laatst geziene."""
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeName": "bag:verblijfsobject",
        "outputFormat": "application/json",
        "srsName": "EPSG:4326",
        "sortBy": "identificatie",
        "count": PAGE_SIZE,
    }
    features, laatste = [], ""
    while True:
        params["FILTER"] = (
            '<Filter xmlns="http://www.opengis.net/fes/2.0"><And>'
            f"<PropertyIsEqualTo><ValueReference>woonplaats</ValueReference><Literal>{woonplaats}</Literal></PropertyIsEqualTo>"
            f"<PropertyIsGreaterThan><ValueReference>identificatie</ValueReference><Literal>{laatste}</Literal></PropertyIsGreaterThan>"
            "</And></Filter>"
        )
        batch = get(BAG_WFS, params=params).json()["features"]
        features.extend(batch)
        print(f"\r📥 BAG: {len(features)} verblijfsobjecten opgehaald...", end="", flush=True)
        if len(batch) < PAGE_SIZE:
            break
        laatste = batch[-1]["properties"]["identificatie"]
    print()
    return features


# ----------------------------
# 3. CBS wijken/buurten + punt-in-polygoon
# ----------------------------
def fetch_cbs(collectie, gemeente):
    url = f"{CBS_API}/{collectie}/items"
    params = {"f": "json", "limit": 1000, "gemeentenaam": gemeente}
    gebieden = []
    while url:
        d = get(url, params=params).json()
        params = None  # de 'next'-link bevat de parameters al
        for f in d["features"]:
            naam = f["properties"].get("wijknaam" if collectie == "wijken" else "buurtnaam")
            geom = f["geometry"]
            polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
            rings = [ring for poly in polys for ring in poly]
            xs = [p[0] for r in rings for p in r]
            ys = [p[1] for r in rings for p in r]
            gebieden.append((naam, rings, (min(xs), min(ys), max(xs), max(ys))))
        url = next((l["href"] for l in d.get("links", []) if l.get("rel") == "next"), None)
    return gebieden


def punt_in_rings(x, y, rings):
    """Even-odd ray casting over alle ringen (gaten in polygonen gaan zo vanzelf goed)."""
    binnen = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                binnen = not binnen
            j = i
    return binnen


def zoek_gebied(x, y, gebieden):
    for naam, rings, (x0, y0, x1, y1) in gebieden:
        if x0 <= x <= x1 and y0 <= y <= y1 and punt_in_rings(x, y, rings):
            return naam
    return "Onbekend"


def schone_wijknaam(naam):
    # "Wijk 13 Assendorp" -> "Assendorp"
    return re.sub(r"^Wijk\s+\d+\s+", "", naam or "")


# ----------------------------
# 4. Main
# ----------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--woonplaats", default=WOONPLAATS)
    ap.add_argument("--gemeente", default=GEMEENTE)
    ap.add_argument("--output", default=OUTPUT_XLSX)
    args = ap.parse_args()

    features = fetch_verblijfsobjecten(args.woonplaats)

    print("🗺️  CBS wijken en buurten ophalen...")
    wijken = fetch_cbs("wijken", args.gemeente)
    buurten = fetch_cbs("buurten", args.gemeente)
    print(f"   -> {len(wijken)} wijken, {len(buurten)} buurten")

    rows, gezien = [], set()
    for f in features:
        p = f["properties"]
        if p["identificatie"] in gezien or p.get("status") in UITGESLOTEN_STATUS:
            continue
        if ALLEEN_WONINGEN and "woonfunctie" not in (p.get("gebruiksdoel") or ""):
            continue
        if not f.get("geometry"):
            continue
        gezien.add(p["identificatie"])
        lon, lat = f["geometry"]["coordinates"][:2]
        nr = f"{p['huisnummer']}{p.get('huisletter') or ''}"
        toev = (p.get("toevoeging") or "").strip()
        rows.append({
            "Wijk": schone_wijknaam(zoek_gebied(lon, lat, wijken)),
            "Buurt": zoek_gebied(lon, lat, buurten),
            "Adres": f"{p['openbare_ruimte']} {nr}" + (f" {toev}" if toev else ""),
            "postcode": p.get("postcode") or "",
            "Afgevinkt": "Nee",
            "Opmerkingen": "",
            "lat": round(lat, 7),
            "lon": round(lon, 7),
            # Bepaalt welke adressen op de kaart samen één marker (gebouw) vormen.
            "pand_id": p.get("pandidentificatie") or "",
            # alleen voor sorteren
            "_straat": p["openbare_ruimte"],
            "_nr": int(p["huisnummer"]),
            "_rest": f"{p.get('huisletter') or ''} {toev}",
        })

    df = pd.DataFrame(rows).sort_values(["Wijk", "Buurt", "_straat", "_nr", "_rest"])
    df = df.drop(columns=["_straat", "_nr", "_rest"])
    df.to_excel(args.output, index=False, sheet_name="Master_Sheet")

    print(f"✅ {len(df)} adressen opgeslagen in {args.output}")
    print(df["Wijk"].value_counts().to_string())


if __name__ == "__main__":
    main()
