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

import { useAssignedSites } from '@/hooks/use-sites';

/** Signed-in home: the technician's assigned sites. Tap a site to work its
 * defects (M4). Offline mirror + sync is M3. */
export default function HomeScreen() {
  const { isLoaded, isSignedIn, signOut } = useAuth();
  const { sites, loading, error, refresh } = useAssignedSites();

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
        <Text style={{ fontSize: 22, fontWeight: '700' }}>Your sites</Text>
        <Pressable onPress={() => signOut()} hitSlop={12}>
          <Text style={{ color: '#6b7280' }}>Sign out</Text>
        </Pressable>
      </View>

      <FlatList
        data={sites}
        keyExtractor={(s) => s.id}
        contentContainerStyle={{ flexGrow: 1 }}
        refreshControl={
          <RefreshControl refreshing={loading} onRefresh={refresh} />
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
            {loading ? (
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
