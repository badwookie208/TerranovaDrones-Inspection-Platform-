import { useLocalSearchParams } from 'expo-router';
import { SafeAreaView, Text, View } from 'react-native';

/** Placeholder site screen. M4 replaces this with the geolocated-defect map +
 * detail; M5 adds GPS navigation, mark-resolved, and resolution photos. Data
 * comes from the offline mirror synced via GET /field/sites/{id}/sync (M3). */
export default function SiteScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return (
    <SafeAreaView style={{ flex: 1 }}>
      <View style={{ flex: 1, padding: 24, gap: 12 }}>
        <Text style={{ fontSize: 16, fontWeight: '600' }}>Defects</Text>
        <Text style={{ color: '#6b7280' }}>
          The map of this site&apos;s faults — tap one, navigate to it, and mark
          it resolved with a photo — arrives in the next milestones (M4/M5),
          backed by the offline sync (M3).
        </Text>
        <Text style={{ color: '#9ca3af', fontSize: 12, marginTop: 8 }}>
          site {id}
        </Text>
      </View>
    </SafeAreaView>
  );
}
