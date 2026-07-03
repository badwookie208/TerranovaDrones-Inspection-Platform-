import { useAuth, useUser } from '@clerk/clerk-expo';
import { Redirect } from 'expo-router';
import {
  ActivityIndicator,
  Pressable,
  SafeAreaView,
  Text,
  View,
} from 'react-native';

/** Signed-in home. M1 is auth + shell only — the assigned-site list is M2, the
 * offline sync M3, the map + remediation M4/M5. */
export default function HomeScreen() {
  const { isLoaded, isSignedIn, signOut } = useAuth();
  const { user } = useUser();

  if (!isLoaded) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
        <ActivityIndicator />
      </View>
    );
  }
  if (!isSignedIn) {
    return <Redirect href="/sign-in" />;
  }

  return (
    <SafeAreaView style={{ flex: 1 }}>
      <View style={{ flex: 1, padding: 24, gap: 16 }}>
        <Text style={{ fontSize: 22, fontWeight: '700' }}>Terranova Field</Text>
        <Text style={{ color: '#4b5563' }}>
          Signed in as {user?.primaryEmailAddress?.emailAddress ?? 'unknown'}.
        </Text>
        <Text style={{ color: '#6b7280' }}>
          Your assigned sites will appear here (M2). Tap a site to work its
          defects on the map, offline, and mark them resolved.
        </Text>
        <View style={{ flex: 1 }} />
        <Pressable
          onPress={() => signOut()}
          style={{
            borderWidth: 1,
            borderColor: '#d1d5db',
            borderRadius: 8,
            paddingVertical: 12,
            alignItems: 'center',
          }}
        >
          <Text style={{ fontWeight: '600' }}>Sign out</Text>
        </Pressable>
      </View>
    </SafeAreaView>
  );
}
