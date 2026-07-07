/** GPS navigation hand-off (M5). We don't do in-app turn-by-turn — we open the
 * device's Maps app at the defect's coordinates. The Google Maps universal URL
 * opens directions on both iOS and Android (falling back to the browser), so
 * one URL covers both platforms. Pure + testable. */

export function directionsUrl(lat: number, lng: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;
}
