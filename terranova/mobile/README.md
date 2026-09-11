# Terranova Field (mobile)

React Native / **Expo** app for field technicians — find and remediate faults
on-site, offline, with GPS navigation. The interactive sibling of the EPC
punch-list. See `docs/scoping/technician-mobile-app-2026-07-02.md` and
`docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md`.

> **⚠️ Unverified in-repo.** This scaffold (M1) was authored without an Expo
> runtime and is **not** part of CI. Before relying on it, run `npm install`
> then `npx expo start` on a machine with the Expo toolchain and fix any
> version/config drift (`npx expo install --fix`). The dependency versions
> target **Expo SDK 52** but should be reconciled with `npx expo install`.

## What's here (M1 — scaffold + auth)

- **Expo Router** app (`app/_layout.tsx`, `app/index.tsx`, `app/sign-in.tsx`).
- **Clerk auth** (`@clerk/clerk-expo`) — same instance as the web app, so
  technicians sign in with their real org credentials. Token cached in the
  device secure store (`src/lib/token-cache.ts`).
- **API client stub** (`src/lib/api.ts`) — Bearer'd fetch against the backend.

Shipped since: assigned-site list (M2), offline-first SQLite sync against
`GET /field/sites/{id}/sync` (M3). In progress: map + defect detail (M4 — this
adds Mapbox). Later: GPS nav + mark-resolved + resolution photos (M5).

## ⚠️ From M4 on, this app needs a custom dev build — **not Expo Go**

M4 adds `@rnmapbox/maps`, a **native** module. Expo Go can't load it, so local
dev + testing run against a custom **development build** (Expo dev client). Build
it once per device/simulator, then iterate with fast refresh as usual:

```bash
npx expo run:ios            # or: eas build --profile development --platform ios
npx expo run:android        # local native build -> installs the dev client
npx expo start --dev-client # then start the bundler against that dev client
```

## Setup

```bash
cd terranova/mobile
npm install
cp .env.example .env.local   # then fill in the values (incl. the Mapbox token)
# then build + launch the dev client (see the dev-build section above)
```

`.env.local`:
- `EXPO_PUBLIC_CLERK_PUBLISHABLE_KEY` — from the Clerk dashboard (the **same**
  Clerk instance the web frontend uses).
- `EXPO_PUBLIC_API_BASE_URL` — e.g. `https://api.terranovadronesplatform.com`.
- `EXPO_PUBLIC_MAPBOX_TOKEN` — Mapbox **public** access token (runtime map tiles).

## Maps / Mapbox (M4) — two tokens, founder action

Mapbox needs **two different tokens**:
- **Public access token** → `EXPO_PUBLIC_MAPBOX_TOKEN` in `.env.local`. Used at
  runtime to fetch tiles.
- **Secret downloads token** (scope `DOWNLOADS:READ`) → the
  `RNMAPBOX_MAPS_DOWNLOAD_TOKEN` **environment variable** at build time. The
  `@rnmapbox/maps` config plugin (registered in `app.json`) reads it to fetch
  the native SDK **during the build** — so a dev/EAS build **fails to compile
  without it**. Export it in your shell before a local `expo run:*`, or set it
  as an EAS secret (`eas secret:create --name RNMAPBOX_MAPS_DOWNLOAD_TOKEN`).
  Never commit it.

```bash
export RNMAPBOX_MAPS_DOWNLOAD_TOKEN=sk_...   # then build the dev client
npx expo run:ios
```

## Builds / release (EAS) — founder, long lead

`eas.json` has development / preview / production profiles. Release needs:
- An **Apple Developer Program** account ($99/yr) and a **Google Play Console**
  account ($25 one-time) — start these early; approval + review take days.
- `npx eas build:configure` to set the real `extra.eas.projectId` in `app.json`.
- An app icon + splash + a privacy policy URL (both stores require these).

```bash
npx eas build --profile preview --platform all   # internal test builds
npx eas submit --profile production               # store submission
```

## iOS export compliance

`app.json` declares `ios.infoPlist.ITSAppUsesNonExemptEncryption: false`.
Without it, App Store Connect blocks every build behind a manual
export-compliance question.

That is a **declaration to a regulator**, not a build setting, so here is the
evidence for it (measured 2026-09-11):

- `expo-secure-store` — the iOS Keychain, OS-provided ⇒ exempt. Used only by
  `src/lib/token-cache.ts`, for the Clerk session token.
- `expo-crypto` — declared in `package.json` but **never imported** (0 usages
  across `src/` and `app/`).
- Every network call is `https`; no plaintext remote endpoints.
- No custom, proprietary, or otherwise non-standard cryptography.

⛔ Its truth depends on a fact that can change silently: `app.json` cannot hold
a comment, and the evidence lives in `package.json`, which anyone can add a
dependency to. `src/lib/export-compliance.test.ts` ties the two together and
fails if a cipher library appears. **If that test fails, the declaration may
have become false — that is a question for a person, not a test edit.**

## CI

The mobile app **is** in CI: the `jest + tsc (terranova/mobile)` shard
(`.github/workflows/ci.yml`) runs on every PR, added by #695.

⚠️ It runs jest and `tsc` only. It does **not** run an EAS build, so a change
that type-checks and passes tests can still fail to build for a device — and
nothing in CI will say so.
