import { useAuth, useSignIn } from '@clerk/clerk-expo';
import { Redirect, useRouter } from 'expo-router';
import { useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  SafeAreaView,
  Text,
  TextInput,
  View,
} from 'react-native';

import { Logo } from '@/components/logo';

const inputStyle = {
  borderWidth: 1,
  borderColor: '#d1d5db',
  borderRadius: 8,
  paddingHorizontal: 12,
  paddingVertical: 12,
  fontSize: 16,
} as const;

function clerkError(e: unknown): string {
  return (
    (e as { errors?: { message?: string }[] })?.errors?.[0]?.message ??
    'Something went wrong. Please try again.'
  );
}

/** Passwordless email-code sign-in (Clerk). Field techs enter their org email,
 * receive a one-time code, and verify it — no passwords to manage on shared
 * field phones. Uses the `email_code` first factor of the same Clerk instance
 * as the web app. */
export default function SignInScreen() {
  const { isSignedIn } = useAuth();
  const { signIn, setActive, isLoaded } = useSignIn();
  const router = useRouter();
  const [stage, setStage] = useState<'email' | 'code'>('email');
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (isSignedIn) return <Redirect href="/" />;

  async function sendCode() {
    if (!isLoaded || busy || !email) return;
    setBusy(true);
    setError(null);
    try {
      const attempt = await signIn.create({ identifier: email.trim() });
      const factor = attempt.supportedFirstFactors?.find(
        (f) => f.strategy === 'email_code',
      );
      const emailAddressId = (
        factor as { emailAddressId?: string } | undefined
      )?.emailAddressId;
      if (!emailAddressId) {
        setError(
          "We couldn't start email sign-in for this account. Please contact your administrator.",
        );
        return;
      }
      await signIn.prepareFirstFactor({
        strategy: 'email_code',
        emailAddressId,
      });
      setStage('code');
    } catch (e) {
      setError(clerkError(e));
    } finally {
      setBusy(false);
    }
  }

  async function verifyCode() {
    if (!isLoaded || busy || !code) return;
    setBusy(true);
    setError(null);
    try {
      const attempt = await signIn.attemptFirstFactor({
        strategy: 'email_code',
        code: code.trim(),
      });
      if (attempt.status === 'complete') {
        await setActive({ session: attempt.createdSessionId });
        router.replace('/');
      } else {
        setError(`Couldn't finish sign-in (status: ${attempt.status}).`);
      }
    } catch (e) {
      setError(clerkError(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={{ flex: 1 }}>
      <View style={{ flex: 1, padding: 24, justifyContent: 'center', gap: 12 }}>
        <View style={{ alignItems: 'center', marginBottom: 8 }}>
          <Logo size={104} />
          <Text style={{ fontSize: 24, fontWeight: '700', marginTop: 8 }}>
            Terranova Field
          </Text>
        </View>

        {stage === 'email' ? (
          <>
            <Text style={{ color: '#6b7280', marginBottom: 12 }}>
              Enter your Terranova email and we&apos;ll send you a sign-in code.
            </Text>
            <TextInput
              value={email}
              onChangeText={setEmail}
              placeholder="Email"
              autoCapitalize="none"
              keyboardType="email-address"
              autoComplete="email"
              style={inputStyle}
              testID="email"
            />
            {error ? <Text style={{ color: '#b91c1c' }}>{error}</Text> : null}
            <Pressable
              onPress={sendCode}
              disabled={busy || !email}
              style={{
                backgroundColor: '#1e3a5f',
                borderRadius: 8,
                paddingVertical: 14,
                alignItems: 'center',
                opacity: busy || !email ? 0.6 : 1,
              }}
              testID="send-code"
            >
              {busy ? (
                <ActivityIndicator color="#fff" />
              ) : (
                <Text
                  style={{ color: '#fff', fontWeight: '600', fontSize: 16 }}
                >
                  Send code
                </Text>
              )}
            </Pressable>
          </>
        ) : (
          <>
            <Text style={{ color: '#6b7280', marginBottom: 12 }}>
              Enter the 6-digit code we sent to {email}.
            </Text>
            <TextInput
              value={code}
              onChangeText={setCode}
              placeholder="123456"
              keyboardType="number-pad"
              autoComplete="one-time-code"
              style={inputStyle}
              testID="code"
            />
            {error ? <Text style={{ color: '#b91c1c' }}>{error}</Text> : null}
            <Pressable
              onPress={verifyCode}
              disabled={busy || !code}
              style={{
                backgroundColor: '#1e3a5f',
                borderRadius: 8,
                paddingVertical: 14,
                alignItems: 'center',
                opacity: busy || !code ? 0.6 : 1,
              }}
              testID="verify-code"
            >
              {busy ? (
                <ActivityIndicator color="#fff" />
              ) : (
                <Text
                  style={{ color: '#fff', fontWeight: '600', fontSize: 16 }}
                >
                  Verify & sign in
                </Text>
              )}
            </Pressable>
            <Pressable
              onPress={() => {
                setStage('email');
                setCode('');
                setError(null);
              }}
              hitSlop={12}
              style={{ alignItems: 'center', paddingVertical: 8 }}
            >
              <Text style={{ color: '#6b7280' }}>Use a different email</Text>
            </Pressable>
          </>
        )}
      </View>
    </SafeAreaView>
  );
}
