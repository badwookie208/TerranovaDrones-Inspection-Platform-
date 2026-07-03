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

Not yet built (later milestones): assigned-site list (M2), offline-first SQLite
sync against `GET /field/sites/{id}/sync` (M3), map + defect detail (M4), GPS
nav + mark-resolved + resolution photos (M5).

## Setup

```bash
cd terranova/mobile
npm install
cp .env.example .env.local   # then fill in the two values
npx expo start               # scan the QR with Expo Go, or launch a simulator
```

`.env.local`:
- `EXPO_PUBLIC_CLERK_PUBLISHABLE_KEY` — from the Clerk dashboard (the **same**
  Clerk instance the web frontend uses).
- `EXPO_PUBLIC_API_BASE_URL` — e.g. `https://api.terranovadronesplatform.com`.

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

## CI

The mobile app is intentionally **out of the current CI shards** (they build the
web frontend + backend). A follow-up can add an Expo lint/type-check job once
`npm install` is pinned in a CI runner.
