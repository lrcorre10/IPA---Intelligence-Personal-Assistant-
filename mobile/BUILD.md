# Shipping IPA to TestFlight & the App Store (EAS)

You already have an **Apple Developer account**, so you can go all the way to the
App Store. EAS (Expo Application Services) builds and signs the iOS app in the
cloud — you don't need Xcode for the happy path.

> Bundle identifier is set to **`com.lucasroberto.ipa`** in
> [`app.json`](app.json). Change it there if you want a different one (it must be
> unique across the App Store).

---

## One-time setup

```bash
npm install -g eas-cli        # the EAS command-line tool
cd mobile
eas login                     # log in with your Expo account (free — create at expo.dev)
eas init                      # links this project to an EAS project id
```

`eas init` writes an `extra.eas.projectId` into `app.json` — commit that.

---

## A) Fastest real device build (no App Store) — "preview"

An ad-hoc build you can install directly on **registered** devices.

```bash
eas device:create             # register your iPhone (follow the QR/profile steps)
eas build --profile preview --platform ios
```

When it finishes, EAS gives you a QR/link — open it on the registered iPhone to
install. This is the quickest way to test the *real* app (not Expo Go).

## B) TestFlight (recommended path to "on my iPhone like a real app")

```bash
eas build --profile production --platform ios
eas submit --profile production --platform ios
```

- `eas build` prompts to log into your **Apple Developer** account and creates
  the signing certificate + provisioning profile for you (let EAS manage them).
- `eas submit` uploads the build to **App Store Connect**.
- In [App Store Connect](https://appstoreconnect.apple.com) → your app →
  **TestFlight**, add yourself as a tester. Install the **TestFlight** app on your
  iPhone and the build appears there. This is the normal way to run your own app
  on your device for 90 days per build, no cables.

## C) Public App Store release

After the build is in App Store Connect:

1. Create the app record (name, bundle id, SKU) if `eas submit` didn't.
2. Fill in **required metadata**: description, keywords, support URL, **privacy
   policy URL**, screenshots (6.7" and 6.1" iPhone), category, age rating.
3. Complete the **App Privacy** questionnaire — ⚠️ **be truthful**: this app sends
   the user's typed messages to your backend, which forwards them to OpenAI.
   Declare "User Content" collection accordingly.
4. Submit for **App Review**.

---

## Before you submit — production checklist

These are **not done yet** and matter for a real release:

- [ ] **Backend on a public HTTPS URL.** The app currently points at your Mac's
      LAN IP over HTTP. Deploy the backend (Render/Fly/Railway/AWS), then set the
      production URL in [`config.js`](config.js). Apple requires HTTPS (ATS); the
      `NSAllowsLocalNetworking` exception in `app.json` is for LAN *testing* only.
- [ ] **Authentication.** `/chat` is open by design in the demo. Add auth before
      a public launch (Sign in with Apple pairs well) so you're not exposing an
      unauthenticated, paid LLM endpoint to the world.
- [ ] **Real app icon & splash.** Replace the placeholder art in `assets/`.
- [ ] **Privacy policy** hosted at a public URL.
- [ ] **Content moderation / report mechanism.** Apple scrutinizes AI chat apps.
      Your three guardrail layers already help a lot here — mention them in the
      review notes.

## Useful commands

| Command | Does |
|---|---|
| `npx expo-doctor` | Diagnose config/dependency issues |
| `eas build:list` | See past builds |
| `eas build --profile preview --platform ios` | Ad-hoc device build |
| `eas build --profile production --platform ios` | Store build |
| `eas submit --profile production --platform ios` | Upload to App Store Connect |
