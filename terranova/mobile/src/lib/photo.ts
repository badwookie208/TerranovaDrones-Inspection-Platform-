import * as FileSystem from 'expo-file-system/legacy';
import * as ImagePicker from 'expo-image-picker';

import { queuePhoto } from '@/lib/db/sync';

/** Capture a resolution photo (M5 β.2): open the camera, persist the shot to
 * app storage, and enqueue it for offline upload. Device-only (camera + file
 * system). The outbox drain uploads it (multipart) and deletes the file on
 * success. Returns why it ended so the caller can message the tech. */

export type CaptureResult = 'queued' | 'canceled' | 'denied' | 'error';

const PHOTO_DIR = `${FileSystem.documentDirectory ?? ''}defect-photos/`;

export async function captureResolutionPhoto(
  defectId: string,
): Promise<CaptureResult> {
  const perm = await ImagePicker.requestCameraPermissionsAsync();
  if (!perm.granted) return 'denied';

  const result = await ImagePicker.launchCameraAsync({ quality: 0.5 });
  const asset = result.canceled ? null : result.assets[0];
  if (!asset) return 'canceled';

  try {
    await FileSystem.makeDirectoryAsync(PHOTO_DIR, { intermediates: true });
    const dest = `${PHOTO_DIR}${defectId}-${Date.now()}.jpg`;
    await FileSystem.copyAsync({ from: asset.uri, to: dest });
    queuePhoto(defectId, dest);
    return 'queued';
  } catch {
    return 'error';
  }
}
