import { queuePhoto } from '@/lib/db/sync';

/** Capture a resolution photo (M5 β.2): open the camera, persist the shot to
 * app storage, and enqueue it for offline upload. The outbox drain uploads it
 * (multipart) and deletes the file on success.
 *
 * The native modules (camera, file system) are imported LAZILY, inside the
 * function — so merely loading this module (and the site screen) never touches
 * native code. If a dev build is out of date and missing a native module, the
 * app still loads and works; only this action fails (returns 'error') instead
 * of crashing the whole app. Returns why it ended so the caller can message the
 * tech. */

export type CaptureResult = 'queued' | 'canceled' | 'denied' | 'error';

export async function captureResolutionPhoto(
  defectId: string,
): Promise<CaptureResult> {
  try {
    const ImagePicker = await import('expo-image-picker');
    const FileSystem = await import('expo-file-system/legacy');

    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return 'denied';

    const result = await ImagePicker.launchCameraAsync({ quality: 0.5 });
    const asset = result.canceled ? null : result.assets[0];
    if (!asset) return 'canceled';

    const dir = `${FileSystem.documentDirectory ?? ''}defect-photos/`;
    await FileSystem.makeDirectoryAsync(dir, { intermediates: true });
    const dest = `${dir}${defectId}-${Date.now()}.jpg`;
    await FileSystem.copyAsync({ from: asset.uri, to: dest });
    queuePhoto(defectId, dest);
    return 'queued';
  } catch {
    return 'error';
  }
}
