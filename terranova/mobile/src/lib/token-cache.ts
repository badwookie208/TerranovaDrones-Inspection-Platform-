import * as SecureStore from 'expo-secure-store';

/** Clerk token cache backed by the device secure store (Keychain / Keystore).
 * Best-effort — never throws (a failed cache is a re-login, not a crash). */
export const tokenCache = {
  async getToken(key: string): Promise<string | null> {
    try {
      return await SecureStore.getItemAsync(key);
    } catch {
      return null;
    }
  },
  async saveToken(key: string, value: string): Promise<void> {
    try {
      await SecureStore.setItemAsync(key, value);
    } catch {
      /* ignore — non-fatal */
    }
  },
};
