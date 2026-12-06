# Wijkkaart Zwolle

Interactieve kaart van alle ~70.000 adressen in Zwolle. Teams vinken adressen af in een
Google Sheet. Elk uur haalt een GitHub Action de sheet op en publiceert een verse kaart op
GitHub Pages: groen = klaar, rood = nog te doen, paarse rand = er staat een opmerking.

Gebaseerd op [roadeen/wijkkaart](https://github.com/roadeen/wijkkaart) (Rotterdam).

## Hoe het werkt

```
PDOK BAG + CBS ──fetch_adressen.py──▶ Excel ──(eenmalig importeren)──▶ Google Sheet
                                                                          │ teams vinken af
                    GitHub Pages ◀──generate_map.py (GitHub Action, elk uur)┘
```

| Bestand | Wat het doet |
|---|---|
| `fetch_adressen.py` | Haalt alle adressen van woonplaats Zwolle op via de PDOK BAG WFS en koppelt ze aan een CBS-wijk en -buurt. Schrijft `Adressen_Checklist_Zwolle.xlsx`. Duurt ~30 seconden. |
| `generate_map.py` | Leest de Google Sheet en maakt `site/index.html` (~3 MB). |
| `.github/workflows/update-map.yml` | Draait `generate_map.py` elk uur en publiceert het resultaat op GitHub Pages. |

### Verschillen met het origineel

- **Geen BAG-download van enkele GB's.** De adressen komen rechtstreeks van de PDOK API en zijn altijd actueel. Statussen zoals "gevormd" (nog in aanbouw) en "ingetrokken" worden overgeslagen.
- **Wijk en buurt** komen uit de officiële CBS-indeling (2025) in plaats van uit de postcode.
- **Eén marker per gebouw** (BAG-pand): alle woningen in een flat staan samen in één popup.
- **Lichte kaart.** De folium-versie zou met 70.000 adressen tientallen MB's worden; deze kaart is ~3 MB doordat popups pas bij een klik worden opgebouwd.
- **Publiceren via GitHub Pages Actions** in plaats van `index.html` via de API te committen. Daardoor is geen `GITHUB_TOKEN`-secret nodig en groeit de repo niet elk uur.

## Kolommen in de sheet

| Kolom | |
|---|---|
| `Wijk`, `Buurt` | CBS-indeling |
| `Adres`, `postcode` | |
| `Gebruiksdoel` | bv. woonfunctie, winkelfunctie: handig om op te filteren |
| `Afgevinkt` | `Ja` of `Nee` (een selectievakje werkt ook) |
| `Opmerkingen` | vrije tekst; verschijnt in de popup en geeft de marker een paarse rand |
| `lat`, `lon` | niet aanpassen |
| `bag_id`, `pand_id` | niet aanpassen; `pand_id` bepaalt welke adressen samen één marker vormen |

> ⚠️ De kaart is openbaar. Alles in `Opmerkingen` is voor iedereen met de link te lezen:
> zet er geen namen of andere persoonsgegevens in.

## Installatie

### 1. Adressenlijst maken

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python fetch_adressen.py
```

Om alleen woningen mee te nemen: zet `ALLEEN_WONINGEN = True` in `fetch_adressen.py`.

### 2. Google Sheet

1. Ga naar Google Drive → **Nieuw → Bestand uploaden** → `Adressen_Checklist_Zwolle.xlsx`.
2. Open het bestand en kies **Bestand → Opslaan als Google Spreadsheet**.
3. Controleer dat het tabblad `Master_Sheet` heet.

### 3. Service account (automation account)

1. Maak in [console.cloud.google.com](https://console.cloud.google.com/) een project aan.
2. Ga naar **APIs & Services → Library** en zet de **Google Sheets API** en de **Google Drive API** aan.
3. Ga naar **IAM & Admin → Service Accounts → Create service account**. Rollen zijn niet nodig.
4. Kies het account → **Keys → Add key → Create new key → JSON**. Sla de key op als `credentials.json` in deze map; die staat in `.gitignore`.
5. Deel de Google Sheet met het e-mailadres van het service account (`…@….iam.gserviceaccount.com`) en geef het **Lezer**-rechten.

Lokaal testen:

```bash
.venv/bin/python generate_map.py                 # leest de sheet met credentials.json
.venv/bin/python generate_map.py --xlsx Adressen_Checklist_Zwolle.xlsx   # zonder Google
xdg-open site/index.html
```

### 4. GitHub

1. Ga naar **Settings → Secrets and variables → Actions**:
   - Secret `GOOGLE_CREDENTIALS_JSON`: de volledige inhoud van `credentials.json`
   - Secret `CARTO_API_KEY` (optioneel): aan te vragen op <https://carto.com/basemaps/apikey>
   - Variable `SHEET_ID` (aanbevolen): het ID uit de sheet-URL `docs.google.com/spreadsheets/d/<SHEET_ID>/edit`. Zonder `SHEET_ID` wordt de sheet op naam gezocht (`SHEET_NAME`, standaard `Adressen_Checklist_Zwolle`).
2. Zet onder **Settings → Pages → Source** de bron op **GitHub Actions**.
3. Start onder **Actions → Update Map → Run workflow** de eerste run. Daarna draait hij elk uur vanzelf.

De kaart staat dan op `https://<gebruiker>.github.io/<repo>/`.
