# Hand-off: where "Is This Price Fair?" stands (21 Dec 2026)

Read this first when picking the work up again, in any account or on any computer.

## What it is
An app that reads a bill or a quote (photo, read on the phone) and says, line by line, whether each price is
fair for that place. Android app, iPhone/web app, and one small server. Everything runs free.

- Blueprint (100+ pages): https://claude.ai/artifact/VfFEVMwBDmJhJifSLiocRV
- Code: https://github.com/jjoker2197-debug/is-this-price-fair (public)
- Web / iPhone app: https://jjoker2197-debug.github.io/is-this-price-fair/
- Android app: https://github.com/jjoker2197-debug/is-this-price-fair/releases/latest/download/IsThisPriceFair.apk
- Server: https://pricefair-api.onrender.com (`/health` shows what it is running)

## How it is published
| Part | Where | How it updates |
|---|---|---|
| Server | Render free web service, Root Directory `backend` | Rebuilds by itself on every push to `main` that changes `backend/` |
| Web app | GitHub Pages (Actions workflow) | Rebuilds by itself on every push to `main` |
| Android APK | GitHub Releases (Actions workflow) | Push a tag `vX.Y.Z`; the APK link above never changes |

Commits are made as `jjoker2197-debug` with the GitHub no-reply address. Accounts (GitHub, Render) belong to the
owner: they sign in and type any codes themselves. No passwords or keys are stored in this project.

## What the app does today (v0.3.0)
- 17 app languages (English first; people pick their own). Photos read in about 55 languages, on the phone.
- Any place in the world: country, state, district, city, town, village (OpenStreetMap search via the server,
  Nominatim backup). Location only on tap, rounded to about 1 km, never stored.
- 219 everyday items (vehicle, phone/laptop, appliance, home repair, health, salon, tailoring, laundry, farm).
- Prices, each line labelled with what it rests on:
  - **Real** (India): `backend/data/real_prices.csv`, prices posted online, one row per source with link + date.
  - **Estimate** (193 other countries): India's prices x World Bank price level, `backend/data/price_levels.csv`.
  - **Demo**: made-up placeholders in `backend/data/demo_base_prices.csv` for items with no real price yet.
  - **Shared here**: bills people share with "I paid this - share these prices".
- Unclear lines ("Battery 5500": bike or car?) ask "Which one?" with one tap.

## Still to do (most useful first)
1. **Keep shared prices across restarts.** Render's free disk is wiped on restart. The code is ready: the owner
   creates a free PostgreSQL database (for example neon.tech), copies its connection string and adds it in
   Render > Environment as `DATABASE_URL`. `/health` then shows `"shared_prices_kept": true`.
2. More real prices: salon (only chain prices found online), electrician/plumber visits, clutch plate, spark plug,
   air filter, washing machine, TV and microwave repair, pest control (bills are per job, catalogue is per sq ft).
3. Real price lists for other countries, to replace the estimates where people use the app most.
4. Google Play / App Store listing (needs paid developer accounts, so not done in the free launch).

## Work on it again
```
git clone https://github.com/jjoker2197-debug/is-this-price-fair
cd is-this-price-fair/backend
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest -q            # 147 tests
.venv/Scripts/python -m uvicorn pricefair.api:app --port 8000
```
- Android: JDK 17 + Android SDK + Gradle 8.9, then `gradle assembleDebug testDebugUnitTest` in `android/`.
  Screenshots of every screen are written to `android/app/build/screens/`.
- Text in the apps lives in `backend/data/i18n/<lang>.json` ("app" section). After editing, run
  `python tools/gen_android_strings.py` and `python tools/gen_web_i18n.py`.
- To add real prices: add rows to `backend/data/real_prices.csv` (item_code, low, high, source, url, checked_on).
  An item needs prices from more than one kind of seller, or it gives one-sided answers.

## Rules the work has followed
- Never show demo or estimated prices as real; label them.
- Photos never leave the phone. No names, phone numbers or addresses stored; contributors are one-way hashes.
- The owner does every sign-in, verification code, payment and secret (like the database string) themselves.
- Don't copy any other company's branding. Colours: #08080E background, #B6FF00 lime, #FFBE5D orange,
  #FD5D5D coral, #2A2A2E cards.
- Free only: no paid services without asking first.
