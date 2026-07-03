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

const inputStyle = {
  borderWidth: 1,
  borderColor: '#d1d5db',
  borderRadius: 8,
  paddingHorizontal: 12,
  paddingVertical: 12,
  fontSize: 16,
} as const;

export default function SignInScreen() {
  const { isSignedIn } = useAuth();
  const { signIn, setActive, isLoaded } = useSignIn();
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (isSignedIn) return <Redirect href="/" />;

  async function onSubmit() {
    if (!isLoaded || busy) return;
    setBusy(true);
    setError(null);
    try {
      const attempt = await signIn.create({ identifier: email, password });
      if (attempt.status === 'complete') {
        await setActive({ session: attempt.createdSessionId });
        router.replace('/');
      } else {
        setError('Additional verification is required (not supported yet).');
      }
    } catch (e) {
      const msg =
        (e as { errors?: { message?: string }[] })?.errors?.[0]?.message ??
        'Sign-in failed. Check your email and password.';
      setError(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={{ flex: 1 }}>
      <View style={{ flex: 1, padding: 24, justifyContent: 'center', gap: 12 }}>
        <Text style={{ fontSize: 24, fontWeight: '700', marginBottom: 8 }}>
          Terranova Field
        </Text>
        <Text style={{ color: '#6b7280', marginBottom: 12 }}>
          Sign in with your Terranova account.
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
        <TextInput
          value={password}
          onChangeText={setPassword}
          placeholder="Password"
          secureTextEntry
          style={inputStyle}
          testID="password"
        />
        {error ? <Text style={{ color: '#b91c1c' }}>{error}</Text> : null}
        <Pressable
          onPress={onSubmit}
          disabled={busy || !email || !password}
          style={{
            backgroundColor: '#1e3a5f',
            borderRadius: 8,
            paddingVertical: 14,
            alignItems: 'center',
            opacity: busy || !email || !password ? 0.6 : 1,
          }}
          testID="sign-in"
        >
          {busy ? (
            <ActivityIndicator color="#fff" />
          ) : (
            <Text style={{ color: '#fff', fontWeight: '600', fontSize: 16 }}>
              Sign in
            </Text>
          )}
        </Pressable>
      </View>
    </SafeAreaView>
  );
}
