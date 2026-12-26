# Hand-off: where "Is This Price Fair?" stands (25 Dec 2026)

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

## What the app does today (v1.0.0)
- Any kind of bill: 25 kinds (restaurant, groceries, bike, car, fuel, travel, hotel, hospital, phone, appliances, home
  repair, building, utilities, clothes, beauty, jewellery, furniture, school, events, fun, pets, farm, courier, office,
  rent), about 1,210 items. The whole app takes the look of the bill: photo, video, colour, particles.
- 17 app languages. Photos read in about 55 languages, on the phone. Web and Android share the same screens (`web/`).
- Any place in the world (OpenStreetMap search via the server). Location only on tap, rounded to about 1 km.
- Every line says what its range rests on: real, live, shared here, estimate, rough guide (README, section 0).
  **The guide prices in `world_guide.txt` were written from general knowledge, not collected.** They are a starting point. The same is true of
  the item names in `world_names.txt` (67 everyday items in 25 languages): a native speaker should look them over.
- A line nothing fits shows "Compare online" with a ready-made search, and is researched if the key below is set.
- Unclear lines ("Battery 5500": bike or car?) ask "Which one?" with one tap.

## Still to do (most useful first)
1. **Live research is on since 2026-12-26** (`TAVILY_API_KEY` in Render, free plan: 1,000 searches a month, one per bill
   line). Found prices and the search count are kept in `pricefair-memory`, a free Render Key Value store made by
   `render.yaml` (`backend/pricefair/memory.py`), so a sleeping server does not search again. Render may empty it at any
   time; it then fills again. Never remove `plan: free` there: the default is a paid size. `/health` shows
   `found_prices_kept` and `searches_this_month`; real use is at https://app.tavily.com.
2. **Let Android updates install over the old app.** Every release needs the same signing key. On the owner's computer
   (Java needed), and keep the file and password safe, they can never be replaced:
   `keytool -genkeypair -v -keystore pricefair.jks -alias pricefair -keyalg RSA -keysize 2048 -validity 10000`
   Then in GitHub > Settings > Secrets and variables > Actions add `PRICEFAIR_KEYSTORE_BASE64` (the file as base64) and
   `PRICEFAIR_KEYSTORE_PASSWORD`. Until then each release has its own key, and people must uninstall the old app first.
3. **Keep shared prices for good.** They are kept in `pricefair-memory` now, which survives sleep and restarts, but Render
   may empty that free store at any time. For a lasting copy the owner creates a free PostgreSQL
   database (for example neon.tech) and adds its connection string in Render > Environment as `DATABASE_URL`.
4. Replace guide prices with collected ones where people use the app most (`real_prices.csv`), first restaurants and groceries.
5. A native speaker should check each translation (`"reviewed": false` in the files).
6. Google Play / App Store listing (needs paid developer accounts).

## Work on it again
```
git clone https://github.com/jjoker2197-debug/is-this-price-fair
cd is-this-price-fair/backend
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest -q            # about 260 tests
.venv/Scripts/python -m uvicorn pricefair.api:app --port 8000
```
- Screens: serve `web/` from any web server; `web/config.json` says where the price server is.
- Android: JDK 17 + Android SDK, then `gradlew assembleDebug testDebugUnitTest` in `android/`. Pushing to a `feat/...` branch
  runs the app on a virtual phone and puts screenshots on the `ci-screens` branch.
- Text in the apps lives in `backend/data/i18n/<lang>.json` ("app" section). After editing, run
  `python tools/gen_android_strings.py` and `python tools/gen_web_i18n.py`.
- To add real prices: add rows to `backend/data/real_prices.csv` (item_code, low, high, source, url, checked_on).
  An item needs prices from more than one kind of seller, or it gives one-sided answers.

## Rules the work has followed
- Never show demo or estimated prices as real; label them.
- Photos never leave the phone. No names, phone numbers or addresses stored; contributors are one-way hashes.
- The owner does every sign-in, verification code, payment and secret (like the database string) themselves.
- Don't copy any other company's branding. Photos and videos: only free licences, listed in `web/media/credits.json`.
- Free only: no paid services without asking first.
