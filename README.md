# Is This Price Fair? (first working version)

A person photographs a bill or quote. The phone reads the text, the server explains each line in
plain words and compares each price with the usual price in that area. Every confirmed bill makes the
price data better.

```
android/   Android app (Kotlin, Jetpack Compose, on-device text reading in about 55 languages)
web/       Web app for iPhone and any phone browser (plain HTML/JS, reads the photo in the browser)
backend/   Price server (Python, FastAPI): bill parser, item matcher, fair-price engine, API, tests
design/    Graphics: illustrations, SVG sources, Play Store posters, gallery page
tools/     Generators for Android strings, web translations, web icons and graphics
```

## 0. Free launch: how it is hosted

| Part | Where | Cost |
|---|---|---|
| Price server (`backend/`) | Render free web service, set up by `render.yaml` | Free. Rebuilds by itself on every push to `main` (Render GitHub app, this repo only). Sleeps after ~15 min idle; the first check then takes up to a minute |
| iPhone / browser app (`web/`) | GitHub Pages, published by `.github/workflows/pages.yml` | Free |
| Android app | GitHub Releases, built by `.github/workflows/android.yml` on every `v*` tag | Free |

- **Server address:** `web/config.json` holds `{"api": "...", "android": "..."}`. Both apps read it at start, so the
  server can move to another address without anyone reinstalling the app.
- **New Android version:** push a tag such as `v0.2.0`. The APK appears at
  `https://github.com/<owner>/<repo>/releases/latest/download/IsThisPriceFair.apk` (the link never changes).
- **iPhone:** open the web app in Safari, tap Share, then *Add to Home Screen*. It opens full screen like an app.
- **Prices, three kinds, each labelled on every line:**
  - *Real* (India): prices posted online by labs, clinics, service apps and shops, about 65 everyday items,
    in `backend/data/real_prices.csv` (one row per source, with its link and the date it was checked).
  - *Estimate* (every other country): India's prices turned into local money with the World Bank price level
    (`backend/data/price_levels.csv`, from indicator PA.NUS.PRVT.PP, licence CC BY 4.0, © World Bank). The range
    is widened because it is rough. Countries whose prices change too fast for this are left out.
  - *Demo*: made-up placeholders for items with no real price yet (`demo_base_prices.csv`), labelled "demo".
  - Bills people share ("I paid this · share these prices") pull every range toward what is really paid there.
- **Keeping shared prices:** the free server forgets its disk on every restart. To keep shared prices, create a
  free PostgreSQL database (for example at neon.tech), copy its connection string, and add it in Render under
  Environment as `DATABASE_URL`. Without it the app works the same, but shared prices last only until a restart.
  `/health` shows `"shared_prices_kept": true` once it works.
- **Places:** people search any country, state, district, city, town or village, or tap "Use my location".
  The server asks Photon (free OpenStreetMap search, `backend/pricefair/places.py`) and caches answers; the phone's
  position is rounded to about 1 km and never stored. A place with no bills borrows prices from its district,
  state and country, and a country with no bills starts from the World Bank estimate.
- **Licences:** illustrations from unDraw (free, no attribution needed), icons from Material Symbols (Apache 2.0),
  font Plus Jakarta Sans (SIL OFL). See `design/illustrations/CREDITS.md`.

> **All prices in `backend/data/demo_base_prices.csv` are made up for testing.** They are not real market
> prices, and the apps label them "demo". India no longer gets demo points for items that have real prices.

## 1. Run the server on your computer (free)

Needs Python 3.11 or newer.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m uvicorn pricefair.api:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000/docs to try every endpoint in the browser.

If `pip install` fails with "filename too long" on Windows, put the project in a short folder such as
`C:\pricefair` and try again.

## 2. Run the Android app

1. Install Android Studio (free).
2. Open the `android` folder and let Gradle sync. Android Studio adds the Gradle wrapper files if they're missing.
3. Start the server (step 1), then run the app on the emulator. The emulator reaches your computer at
   `http://10.0.2.2:8000/`, which is already set in `android/gradle.properties`.
4. On a real phone on the same Wi-Fi, change `pricefair.apiBaseUrl` in `android/gradle.properties` to
   your computer's local IP address, for example `http://192.168.1.20:8000/`.
5. Pick "Demo City" or "Demo Village", then photograph a bill or type a few lines.

Release builds need an `https://` server address; plain `http` is allowed only in debug builds.

**Build without Android Studio** (needs Java 17 and the Android SDK; `local.properties` holds the SDK path):

```
cd android
gradlew assembleDebug        # app at app/build/outputs/apk/debug/app-debug.apk
gradlew testDebugUnitTest lintDebug
```

## 3. How a check works

1. **Phone:** ML Kit reads the photo offline. Text pieces on the same line are joined into rows
   (`RowGrouper.kt`). The photo is deleted straight away; only text rows are sent.
2. **Parser** (`bill_parser.py`): finds amounts in Indian, US and European number styles, quantity ×
   unit price, tax, discount, subtotal and total rows.
3. **Matcher** (`taxonomy.py`): maps "Brk shoe frnt" or "oli mesin" to a catalogue item, using
   abbreviations, synonyms in several languages and fuzzy matching.
4. **Engine** (`engine.py`, `store.py`): weighted 25th–75th percentile of recent prices. Newer and
   more trusted prices count more (90-day half-life). Thin local data is blended with the parent
   region and scaled by the region's price level, so a village gets a sensible range before it has bills.
5. **Checker** (`checker.py`): a verdict per line and for the whole bill, plus flags for duplicate lines,
   lines that don't multiply out, totals that don't add up, and large "misc" charges. It adds
   questions to ask and a polite message to send.
6. **Contribute (opt-in):** matched prices are saved as quotes (trust 0.6). When the user taps
   "I paid this amount", they are upgraded to confirmed bills (trust 1.0).

## 3a. Languages

**English is the starting language.** People switch the app's language from the welcome screen or the
globe button at the top of every screen, and Android remembers it. On Android 13 and newer, the
language also appears in the phone's own Settings > Apps > Language.

There are three separate language features:

| What | Covered now | Where |
|---|---|---|
| App screens and server replies (summary, questions, polite message) | 17: English, Hindi, Bengali, Marathi, Tamil, Telugu, Gujarati, Kannada, Malayalam, Punjabi, Urdu, Arabic, Swahili, Indonesian, Spanish, Portuguese, French | `backend/data/i18n/<code>.json` |
| Reading a bill photo | About 55 languages, any script: ML Kit for Latin, Devanagari, Chinese, Japanese, Korean; Tesseract for Bengali, Tamil, Arabic, Thai, Cyrillic and the rest (pack downloaded once, a few MB) | `android/.../ocr/BillLanguages.kt` |
| Understanding bill words (total, tax, labour, discount...) | About 40 languages, plus local names for common items in 16 | `backend/pricefair/bill_parser.py`, `backend/data/synonyms.csv` |

Any other language falls back to English, so nothing breaks.

> **All translations are first drafts** (`"reviewed": false` in each file). Have a native speaker check
> each one before launch, then set `"reviewed": true`.

**Add a language:** copy `backend/data/i18n/en.json` to `<code>.json`, translate every value (keep the
`{placeholders}` and `%1$s` as they are), add it to `AppLanguages` in `BillLanguages.kt`, then run:

```
python tools/gen_android_strings.py
cd backend && python -m pytest -q
```

The tests fail if a key or placeholder is missing. To read bills in a new script, add one line to
`BillLanguages.all` with its Tesseract pack name.

## 3b. Look and graphics

The theme uses the reference palette: background `#08080E`, lime `#B6FF00`, orange `#FFBE5D`, coral
`#FD5D5D`, cards `#2A2A2E`. Verdicts always show a badge shape and a word as well as a colour:
fair (lime, tick), a bit high (orange, one arrow), high (`#FF8A5B`, two), very high (coral, three),
unusually cheap (`#7FD4FF`, down arrow), not enough data (grey, question mark).

40 graphics, drawn as code with no AI image tools: 14 illustrations (welcome, home, reading, language pack,
checking, five problem screens, thanks, privacy), 6 verdict badges, 6 category icons, 6 interface icons,
the app icon, and 7 store and social posters. Open `design/graphics/index.html` to see them all.

```
python tools/graphics/make_graphics.py   # draws the SVGs (design/graphics/svg, design/graphics/posters)
python tools/graphics/svg_to_vector.py   # turns them into Android drawables (res/drawable)
python tools/graphics/make_gallery.py    # rebuilds the gallery page
python tools/graphics/export_png.py      # PNG posters for the Play Store (needs: pip install resvg-py)
```

A designer can edit any SVG in Figma or Illustrator and run `svg_to_vector.py` again. Use flat colours
only: Android vectors can't do gradients, masks, text or dashed lines, and the converter says so.

## 4. API

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Server status |
| GET | `/v1/regions` | Regions you can pick |
| GET | `/v1/items?category=vehicle` | Catalogue items |
| GET | `/v1/languages` | Languages the server can answer in |
| POST | `/v1/check` | Check a bill: `rows` (OCR text) or `lines` (structured); `language` picks the reply language |
| POST | `/v1/checks/{id}/outcome` | What the user paid; confirms contributed prices |
| GET | `/v1/prices/search?q=&region_id=&currency=` | Usual price for one item |

## 5. Next steps (blueprint order)

- Get each translation checked by a native speaker; have a designer polish the graphics.
- Try the app on a real phone or emulator: it builds and its unit tests pass, but it hasn't been run on a device yet.
- Update the libraries lint flags as outdated, then rebuild and retest.
- Load real prices for one pilot district and remove the demo data.
- Move from SQLite to the free PostgreSQL tier (same tables) and host the API on a free tier.
- Add more catalogue items and local-language names for each new region.
- Add an AI explanation step for unknown lines, behind a switch, with personal data removed.
