/** Translate backend storage URIs (s3://, file://) into browser-fetchable HTTP URLs.
 *
 * Backend persists pdf_url / orthomosaic_*_url as the raw store URI. In dev,
 * MinIO is reachable at http://localhost:9000/<bucket>/<key>. In prod, set
 * NEXT_PUBLIC_S3_PUBLIC_URL to the CloudFront/S3 public origin.
 */
export function toPublicUrl(uri: string | null | undefined): string | null {
  if (!uri) return null;
  const base = process.env.NEXT_PUBLIC_S3_PUBLIC_URL || '';
  if (uri.startsWith('s3://')) {
    if (!base) return null;
    const path = uri.slice('s3://'.length); // bucket/key
    return `${base.replace(/\/$/, '')}/${path}`;
  }
  if (uri.startsWith('http://') || uri.startsWith('https://')) {
    return uri;
  }
  // file:// URIs from LocalStore aren't browser-fetchable; surface null so
  // the UI can show a fallback.
  return null;
}
