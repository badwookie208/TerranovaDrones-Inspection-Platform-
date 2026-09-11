import appConfig from '../../app.json';
import pkg from '../../package.json';

/**
 * `ITSAppUsesNonExemptEncryption: false` is a DECLARATION TO A REGULATOR, not
 * a build setting. It states that this app uses no encryption beyond what US
 * export rules exempt — HTTPS/TLS and the platform's own keychain.
 *
 * ⛔ ITS TRUTH DEPENDS ON A FACT THAT CAN CHANGE SILENTLY. The declaration
 * lives in `app.json`, which cannot hold a comment; the evidence for it lives
 * in `package.json`, which anyone can add a dependency to. Nothing connects
 * them, so a future `npm install` of a cipher library would make the
 * declaration false with no diff anywhere near it, and the app would keep
 * shipping the old answer.
 *
 * Measured when the declaration was added (2026-09-11):
 *   - `expo-secure-store` — iOS Keychain, OS-provided ⇒ exempt. Used only by
 *     `src/lib/token-cache.ts` for the Clerk session token.
 *   - `expo-crypto` — declared in package.json but **never imported**
 *     (0 usages in src/ and app/).
 *   - All network calls are https; no plaintext remote endpoints.
 *   - No custom, proprietary, or non-standard cryptography.
 *
 * This file makes that evidence fail out loud when it stops being true.
 */

const IOS = (appConfig as { expo: { ios?: Record<string, unknown> } }).expo.ios;

/** Packages implementing encryption beyond the TLS/keychain exemptions. If one
 *  of these appears, the declaration must be re-examined by a person — ⛔ NOT
 *  quietly updated to keep this test green. */
const NON_EXEMPT_CRYPTO = [
  'crypto-js',
  'node-forge',
  'libsodium',
  'libsodium-wrappers',
  'react-native-sodium',
  'tweetnacl',
  'react-native-aes-crypto',
  'react-native-crypto',
  'react-native-quick-crypto',
  'openpgp',
  'jsencrypt',
  'sjcl',
];

describe('iOS export-compliance declaration', () => {
  it('is present, so App Store Connect does not block every build', () => {
    const infoPlist = IOS?.infoPlist as Record<string, unknown> | undefined;
    expect(infoPlist).toBeDefined();
    expect(infoPlist?.ITSAppUsesNonExemptEncryption).toBe(false);
  });

  it('is a real boolean, not the string "false"', () => {
    // ⚠️ A string is truthy. `"false"` in the Info.plist would declare the
    // OPPOSITE of what it appears to say — the failure path producing a
    // plausible-looking value.
    const infoPlist = IOS?.infoPlist as Record<string, unknown>;
    expect(typeof infoPlist.ITSAppUsesNonExemptEncryption).toBe('boolean');
  });

  it('🔴 the premise still holds: no non-exempt crypto dependency', () => {
    // If this fails, DO NOT delete the offending entry from the list. The
    // declaration in app.json may now be false, and that is a question for a
    // person, not a test edit.
    const deps = Object.keys({
      ...(pkg as { dependencies?: Record<string, string> }).dependencies,
      ...(pkg as { devDependencies?: Record<string, string> }).devDependencies,
    });
    const found = deps.filter((d) => NON_EXEMPT_CRYPTO.includes(d));
    expect(found).toEqual([]);
  });

  it('⛔ THE CONTROL: the dependency list is actually being read', () => {
    // Every assertion above is satisfied by an empty list. If the import ever
    // resolves to `{}` — a moved file, a changed tsconfig — this fails instead
    // of the suite passing vacuously on a premise it never checked.
    const deps = Object.keys(
      (pkg as { dependencies?: Record<string, string> }).dependencies ?? {},
    );
    expect(deps.length).toBeGreaterThan(10);
    expect(deps).toContain('expo-secure-store');
  });
});
