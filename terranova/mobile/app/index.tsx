import { useAuth } from '@clerk/clerk-expo';
import { Link, Redirect } from 'expo-router';
import {
  ActivityIndicator,
  FlatList,
  Pressable,
  RefreshControl,
  SafeAreaView,
  Text,
  View,
} from 'react-native';

import { Logo } from '@/components/logo';
import { useAssignedSites } from '@/hooks/use-sites';

/** Signed-in home: the technician's assigned sites. Reads the offline mirror
 * (M3 β.2) and syncs in the background — works with no signal. Tap a site to
 * work its defects (M4). */
export default function HomeScreen() {
  const { isLoaded, isSignedIn, signOut } = useAuth();
  const { sites, loading, syncing, error, unsent, lastSyncedAt, refresh } =
    useAssignedSites();

  const status = error
    ? error
    : lastSyncedAt
      ? `Synced ${new Date(lastSyncedAt).toLocaleTimeString()}`
      : syncing
        ? 'Syncing…'
        : null;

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
      <View
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-between',
          paddingHorizontal: 20,
          paddingTop: 12,
          paddingBottom: 8,
        }}
      >
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
          <Logo size={34} />
          <View>
          <Text style={{ fontSize: 22, fontWeight: '700' }}>Your sites</Text>
          {status ? (
            <Text
              style={{
                fontSize: 12,
                marginTop: 2,
                color: error ? '#b45309' : '#9ca3af',
              }}
            >
              {status}
            </Text>
          ) : null}
          {/* Work the office REFUSED. Deliberately its own persistent banner
              rather than the status line above, which is cleared on every
              refresh — stranded work must not scroll away with a sync notice,
              and it is the one thing on this screen a technician must act on. */}
          {unsent ? (
            <View
              accessibilityRole="alert"
              style={{
                marginTop: 8,
                paddingVertical: 8,
                paddingHorizontal: 10,
                borderRadius: 6,
                borderLeftWidth: 3,
                borderLeftColor: '#b91c1c',
                backgroundColor: '#fef2f2',
              }}
            >
              <Text style={{ fontSize: 13, fontWeight: '600', color: '#7f1d1d' }}>
                {unsent}
              </Text>
              <Text style={{ fontSize: 12, marginTop: 2, color: '#7f1d1d' }}>
                Tell the office — this will not send on its own.
              </Text>
            </View>
          ) : null}
          </View>
        </View>
        <Pressable onPress={() => signOut()} hitSlop={12}>
          <Text style={{ color: '#6b7280' }}>Sign out</Text>
        </Pressable>
      </View>

      <FlatList
        data={sites}
        keyExtractor={(s) => s.id}
        contentContainerStyle={{ flexGrow: 1 }}
        refreshControl={
          <RefreshControl refreshing={syncing} onRefresh={refresh} />
        }
        ListEmptyComponent={
          <View
            style={{
              flex: 1,
              alignItems: 'center',
              justifyContent: 'center',
              padding: 32,
            }}
          >
            {loading || syncing ? (
              <ActivityIndicator />
            ) : (
              <Text style={{ color: '#6b7280', textAlign: 'center' }}>
                {error ??
                  'No sites are assigned to you yet. Ask your admin to assign you.'}
              </Text>
            )}
          </View>
        }
        renderItem={({ item }) => (
          <Link href={`/sites/${item.id}`} asChild>
            <Pressable
              style={{
                paddingHorizontal: 20,
                paddingVertical: 16,
                borderBottomWidth: 0.5,
                borderBottomColor: '#e5e7eb',
              }}
            >
              <Text style={{ fontSize: 16, fontWeight: '600' }}>
                {item.name}
              </Text>
              <Text style={{ color: '#6b7280', fontSize: 13, marginTop: 2 }}>
                {item.capacity_mw != null ? `${item.capacity_mw} MW · ` : ''}
                {item.location_text ?? item.vertical}
              </Text>
            </Pressable>
          </Link>
        )}
      />
    </SafeAreaView>
  );
}
