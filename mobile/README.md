# IPA Mobile (Expo / React Native)

A native chat client for the IPA backend. Talks to `POST /chat` and shows the
guarded answer, the route taken, and any guardrail block reason.

## Features

- **Streaming-style reveal** — answers type out word by word (client-side, so we
  keep the full guardrail metadata the streaming endpoint would drop).
- **Multiple conversations** — create, switch, rename (auto from first message),
  and delete. Everything persists locally via AsyncStorage.
- **Guardrail-aware UI** — blocked replies are visually distinct and show the
  blocking reason; normal replies show the route (`research`/`tools`/`general`).
- **Markdown rendering** of replies (bold, inline code, fenced code, bullets).
- **Long-press to copy**, haptic feedback, suggested prompts on the empty state,
  and a live backend connection indicator (green/red dot).
- **Configurable backend URL** in-app (gear/settings) — persisted.

Structure: [`App.js`](App.js) (UI) · [`src/api.js`](src/api.js) (client) ·
[`src/storage.js`](src/storage.js) (persistence) · [`src/Markdown.js`](src/Markdown.js) ·
[`src/theme.js`](src/theme.js). Build/submit guide: [`BUILD.md`](BUILD.md).

## Test on your iPhone in ~2 minutes (no Xcode, no Apple account)

### 1. Start the backend (in the repo root, one level up)

```bash
cd ..
cp .env.example .env          # if you haven't already
# edit .env and paste your OPENAI_API_KEY (required for real answers)
docker compose up --build
```

The API now listens on `http://0.0.0.0:8003` and is reachable on your LAN.

### 2. Make sure the URL matches your Mac's IP

This app ships pointing at **`http://REDACTED-LAN-IP:8003`** (your Mac's IP at the
time it was generated). If your Mac's IP changed, either:

- edit [`config.js`](config.js), **or**
- change it in-app: tap the **⚙︎ gear** in the top-right and paste the new URL.

Find your Mac's current IP with:

```bash
ipconfig getifaddr en0
```

> ⚠️ Use the LAN IP, **not** `localhost`. On the phone, `localhost` means the
> phone itself.

### 3. Start Expo and open it on your phone

```bash
npm install      # first time only
npm start
```

Then:

1. Install **Expo Go** from the App Store on your iPhone.
2. Make sure the **iPhone and the Mac are on the same Wi-Fi**.
3. Open the **Camera** app and scan the QR code shown in the terminal.
4. It opens in Expo Go and live-reloads as you edit.

The connection dot in the header turns **green** when it can reach the backend.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Header dot is red / "Offline" | Backend not running, wrong IP, or different Wi-Fi. Re-check steps 1–2. |
| QR won't connect | Corporate/guest Wi-Fi often blocks device-to-device. Run `npx expo start --tunnel` instead. |
| "Rate limit exceeded" | The backend rate-limits per IP; wait a few seconds. |
| Answers are empty/generic | `OPENAI_API_KEY` missing in `.env` — the backend runs but can't call the model. |

## What this is / isn't

- **Is:** a working, App-Store-grade *starting point* — a real native UI on the
  real API, testable on a physical device today.
- **Isn't yet:** authenticated, deployed to a public server, or submitted to the
  App Store. Those are the next milestones (see the repo root discussion).

## Next step toward the App Store

When you want a real installable build (not Expo Go) or a TestFlight/App Store
submission, use EAS Build:

```bash
npm install -g eas-cli
eas login          # needs a free Expo account
eas build --platform ios
```

This requires an **Apple Developer account ($99/yr)** for TestFlight / store
submission. EAS handles the iOS signing/provisioning for you.
