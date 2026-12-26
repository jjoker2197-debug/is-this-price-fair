# Is This Price Fair?

A person photographs any bill: restaurant, shop, garage, hospital, hotel, school, wedding. The phone reads the
text, the server compares each line with the usual price in that area, and the app gives a verdict. The whole app
changes its look (photo, video, colour) to match the kind of bill. Every confirmed bill makes the prices better.

```
web/       The app's screens (plain HTML/JS): iPhone and any browser. Themes, photos and videos are in web/media
android/   Android app: the same screens, plus the phone's own camera and text reader (Kotlin)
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

- **Server address:** `web/config.json` holds `{"api": "...", "site": "...", "android": "..."}`. Both apps read it at start, so the
  server can move to another address without anyone reinstalling the app.
- **New Android version:** push a tag such as `v0.2.0`. The APK appears at
  `https://github.com/<owner>/<repo>/releases/latest/download/IsThisPriceFair.apk` (the link never changes).
- **iPhone:** open the web app in Safari, tap Share, then *Add to Home Screen*. It opens full screen like an app.
- **Prices, each labelled on every line with what it rests on:**
  - *Real* (India): prices posted online by labs, clinics, service apps and shops, about 65 everyday items,
    in `backend/data/real_prices.csv` (one row per source, with its link and the date it was checked).
  - *Live*: found on the internet for this bill (`backend/pricefair/research.py`), with links. Loose fruit and
    vegetables come from Open Prices (no key needed, mostly Europe). Everything else needs a free key, see below.
  - *Estimate*: a guide price. `backend/data/world_guide.txt` holds about 960 items in 25 kinds of bill, as usual
    ranges in India. They were written from general knowledge, not collected from shops, so they are only ever shown as
    estimates. For other countries they are converted with today's exchange rate and the World Bank price level
    (`price_levels.csv`, indicator PA.NUS.PRVT.PP, CC BY 4.0), item by item: a phone costs about the same everywhere,
    a haircut does not (`backend/pricefair/guide.py`). The range is widened because it is rougher.
  - *Rough guide*: no item fits, so the usual range of that kind of bill is shown. It never says "very high".
  - Bills people share ("I paid this · share these prices") pull every range toward what is really paid there.
- **Live internet research (optional, free):** make a free account at https://app.tavily.com (1,000 searches a month,
  no card), copy the key, and add it in Render under Environment as `TAVILY_API_KEY`. The server then looks up lines
  that only have an estimate, and remembers each answer for two weeks, also while it sleeps (a free Render Key Value
  store, `backend/pricefair/memory.py`). The searches are spread so that the month's 1,000 do not run out. For a numbered model (iPhone 15) only prices written next to that exact model count, and
  social posts never count. Only the item's words, the state or country and the currency are sent. `/health` shows `"web_search": true` once it works.
- **Keeping shared prices:** the free server forgets its disk on every restart. To keep shared prices, create a
  free PostgreSQL database (for example at neon.tech), copy its connection string, and add it in Render under
  Environment as `DATABASE_URL`. Without it the app works the same, but shared prices last only until a restart.
  `/health` shows `"shared_prices_kept": true` once it works.
- **Places:** people search any country, state, district, city, town or village, or tap "Use my location".
  The server asks Photon (free OpenStreetMap search, `backend/pricefair/places.py`) and caches answers; the phone's
  position is rounded to about 1 km and never stored. A place with no bills borrows prices from its district,
  state and country, and a country with no bills starts from the World Bank estimate.
- **Licences:** every photo and video is listed with its author and licence in `web/media/credits.json` and in the app
  under Credits. Icons from Material Symbols (Apache 2.0), font Plus Jakarta Sans (SIL OFL).

> Prices in `backend/data/demo_base_prices.csv` are made up for the "Demo City" test regions only.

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

Open the `android` folder in Android Studio (free) and press Run, or, with Java 17 and the Android SDK:

```
cd android
gradlew assembleDebug        # app at app/build/outputs/apk/debug/app-debug.apk
gradlew testDebugUnitTest
```

The build copies `web/` into the app, so a change to the screens needs a new release to reach Android, while the
website updates by itself. `.github/workflows/android-test.yml` runs the app on a virtual phone, reads a photo of a
bill and keeps screenshots on the `ci-screens` branch.

## 3. How a check works

1. **Phone:** reads the photo by itself: ML Kit or Tesseract in the Android app, Tesseract.js in a browser
   (`web/reader.js` evens out shadows, removes the table around the paper and joins columns into rows). The photo is
   never uploaded; only text rows are sent.
2. **Parser** (`bill_parser.py`): finds amounts in Indian, US and European number styles, quantity ×
   unit price, tax, discount, subtotal and total rows.
3. **Matcher** (`taxonomy.py`): maps "Brk shoe frnt" or "oli mesin" to a catalogue item, using
   abbreviations, synonyms in several languages and fuzzy matching.
4. **Engine** (`engine.py`, `store.py`): weighted 25th–75th percentile of recent prices. Newer and
   more trusted prices count more (90-day half-life). Thin local data is blended with the parent
   region and scaled by the region's price level, so a village gets a sensible range before it has bills.
5. **Theme** (`themes.py`): the kind of bill is worked out from its items and its header, for the look of the app and
   to choose between items with the same name.
6. **Checker** (`checker.py`): a verdict per line and for the whole bill, plus flags for duplicate lines,
   lines that don't multiply out, totals that don't add up, and large "misc" charges. It adds
   questions to ask and a polite message to send.
7. **Research** (`research.py`, `POST /v1/research`): lines without a collected price are looked up online. At least two
   websites must agree before a range is shown.
8. **Contribute (opt-in):** matched prices are saved as quotes (trust 0.6). When the user taps
   "I paid this amount", they are upgraded to confirmed bills (trust 1.0).

## 3a. Languages

The app starts in the phone's language when it has it, otherwise in English. The button at the top of every screen
changes it.

There are three separate language features:

| What | Covered now | Where |
|---|---|---|
| App screens and server replies (summary, questions, polite message) | 17: English, Hindi, Bengali, Marathi, Tamil, Telugu, Gujarati, Kannada, Malayalam, Punjabi, Urdu, Arabic, Swahili, Indonesian, Spanish, Portuguese, French | `backend/data/i18n/<code>.json` |
| Reading a bill photo | About 55 languages, any script: ML Kit for Latin, Devanagari, Chinese, Japanese, Korean; Tesseract for Bengali, Tamil, Arabic, Thai, Cyrillic and the rest (pack downloaded once, a few MB) | `web/reader.js`, `android/.../ocr/BillLanguages.kt` |
| Understanding bill words (total, tax, labour, discount...) | About 40 languages, plus names of everyday items in 25 (`world_names.txt`) | `backend/pricefair/bill_parser.py`, `backend/data/synonyms.csv` |

Any other language falls back to English, so nothing breaks.

> **All translations are first drafts** (`"reviewed": false` in each file). Have a native speaker check
> each one before launch, then set `"reviewed": true`.

**Add a language:** copy `backend/data/i18n/en.json` to `<code>.json`, translate every value (keep the
`{placeholders}` and `%1$s` as they are), then run:

```
python tools/gen_android_strings.py
python tools/gen_web_i18n.py
cd backend && python -m pytest -q
```

The tests fail if a key or placeholder is missing. To read bills in a new script, add one line to
`BillLanguages.all` with its Tesseract pack name.

## 3b. Look and graphics

Background `#08080E`, and one accent colour, photo, silent video loop and particle effect for each of the 26 themes:
`web/themes.js` and `web/media/<theme>.webp` / `.mp4` (900×1100 photo, 720×880 video). To change a theme, replace its two
files and its entry in `credits.json`. People who ask their phone for less motion or less data get the photo only.
Verdicts always show a word and a shape as well as a colour.

`design/` and `tools/graphics/` hold the earlier drawn graphics and the Play Store posters.

## 4. API

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Server status |
| GET | `/v1/regions` | Regions you can pick |
| GET | `/v1/items?category=vehicle` | Catalogue items |
| GET | `/v1/languages` | Languages the server can answer in |
| POST | `/v1/check` | Check a bill: `rows` (OCR text) or `lines` (structured); `language` picks the reply language |
| POST | `/v1/theme` | What kind of bill these rows look like |
| POST | `/v1/research` | The same as `/v1/check`, after looking up weak lines on the internet |
| POST | `/v1/checks/{id}/outcome` | What the user paid; confirms contributed prices |
| GET | `/v1/prices/search?q=&region_id=&currency=` | Usual price for one item |

## 5. Next steps

See `docs/HANDOFF.md`.
