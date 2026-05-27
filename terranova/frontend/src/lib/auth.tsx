'use client';

/**
 * Dual-mode auth abstraction.
 *
 * - When NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true', useAppAuth() reads from
 *   DevAuthProvider (a localStorage-backed "current dev user"), and the API
 *   client sends `Authorization: Bearer dev-<email>`. The backend pairs this
 *   with its own AUTH_DEV_BYPASS=true to skip Clerk JWT verification.
 *
 * - Otherwise useAppAuth() reads from Clerk's hooks.
 *
 * The implementation is picked at module-load (the env var is inlined by
 * Next.js at build time), so React's rules of hooks aren't violated — the
 * exported `useAppAuth` is a single function for the lifetime of the bundle.
 */
import { useAuth as useClerkAuth, useUser as useClerkUser } from '@clerk/nextjs';
import { useRouter } from 'next/navigation';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

const DEV_BYPASS = process.env.NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true';
const DEV_USER_STORAGE_KEY = 'terranova:dev_user_email';

export const AUTH_DEV_BYPASS_ENABLED = DEV_BYPASS;

export type AppAuth = {
  mode: 'clerk' | 'dev';
  isSignedIn: boolean;
  isLoaded: boolean;
  email: string | null;
  getToken: () => Promise<string | null>;
  signOut: () => Promise<void>;
};

// ---- Dev provider ----

const DevAuthContext = createContext<AppAuth | null>(null);

export function DevAuthProvider({ children }: { children: ReactNode }) {
  const [email, setEmail] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const router = useRouter();

  useEffect(() => {
    setEmail(localStorage.getItem(DEV_USER_STORAGE_KEY));
    setLoaded(true);

    const onStorage = (e: StorageEvent) => {
      if (e.key === DEV_USER_STORAGE_KEY) setEmail(e.newValue);
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);

  const getToken = useCallback(async () => {
    return email ? `dev-${email}` : null;
  }, [email]);

  const signOut = useCallback(async () => {
    localStorage.removeItem(DEV_USER_STORAGE_KEY);
    setEmail(null);
    router.push('/dev-login');
  }, [router]);

  const value = useMemo<AppAuth>(
    () => ({
      mode: 'dev',
      isSignedIn: !!email,
      isLoaded: loaded,
      email,
      getToken,
      signOut,
    }),
    [email, loaded, getToken, signOut],
  );

  return <DevAuthContext.Provider value={value}>{children}</DevAuthContext.Provider>;
}

export function setDevUserEmail(email: string): void {
  localStorage.setItem(DEV_USER_STORAGE_KEY, email);
  // Force a storage event in the current tab too:
  window.dispatchEvent(
    new StorageEvent('storage', { key: DEV_USER_STORAGE_KEY, newValue: email }),
  );
}

function useDevAppAuth(): AppAuth {
  const ctx = useContext(DevAuthContext);
  if (!ctx) {
    throw new Error(
      'DevAuthProvider missing — either wrap your app or set NEXT_PUBLIC_AUTH_DEV_BYPASS=false.',
    );
  }
  return ctx;
}

// ---- Clerk adapter ----

function useClerkAppAuth(): AppAuth {
  const auth = useClerkAuth();
  const { user, isLoaded: userLoaded } = useClerkUser();

  const getToken = useCallback(async () => auth.getToken(), [auth]);
  const signOut = useCallback(async () => {
    await auth.signOut();
  }, [auth]);

  return {
    mode: 'clerk',
    isSignedIn: auth.isSignedIn ?? false,
    isLoaded: auth.isLoaded && userLoaded,
    email: user?.primaryEmailAddress?.emailAddress ?? null,
    getToken,
    signOut,
  };
}

// ---- Exported hook (picked at module load) ----

export const useAppAuth: () => AppAuth = DEV_BYPASS ? useDevAppAuth : useClerkAppAuth;
