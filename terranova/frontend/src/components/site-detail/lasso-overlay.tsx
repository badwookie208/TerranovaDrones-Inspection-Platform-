'use client';

/**
 * Lasso polygon drawing overlay for the site map.
 *
 * Renders an absolutely-positioned SVG capture surface on top of the map
 * container. The parent SiteMap passes a `getLngLat` function (closed-over
 * `mapRef.current.unproject`) so we can convert screen pixels to lat/lng
 * once the user finishes drawing — keeps coordinate math in WGS84 space.
 *
 * Tested only by inspection; verify against a real browser before relying
 * on it for customer demos.
 */
import { useEffect, useRef, useState } from 'react';

interface Props {
  active: boolean;
  /** Convert a screen pixel (relative to the map container) to lat/lng. */
  getLngLat: (x: number, y: number) => { lng: number; lat: number } | null;
  /** Called once on pointerup with the closed polygon (lng/lat pairs). */
  onComplete: (polygon: Array<[number, number]>) => void;
}

export function LassoOverlay({ active, getLngLat, onComplete }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [pixelPoints, setPixelPoints] = useState<Array<[number, number]>>([]);
  const drawingRef = useRef(false);

  useEffect(() => {
    if (!active) {
      setPixelPoints([]);
      drawingRef.current = false;
    }
  }, [active]);

  if (!active) return null;

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!containerRef.current) return;
    containerRef.current.setPointerCapture(e.pointerId);
    drawingRef.current = true;
    const rect = containerRef.current.getBoundingClientRect();
    setPixelPoints([[e.clientX - rect.left, e.clientY - rect.top]]);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!drawingRef.current || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    setPixelPoints((prev) => {
      const last = prev[prev.length - 1];
      // Skip redundant samples within 4px — keeps the polygon manageable.
      if (last && Math.hypot(x - last[0], y - last[1]) < 4) return prev;
      return [...prev, [x, y]];
    });
  };

  const onPointerUp = () => {
    if (!drawingRef.current) return;
    drawingRef.current = false;
    if (pixelPoints.length < 3) {
      setPixelPoints([]);
      return;
    }
    const polygon: Array<[number, number]> = [];
    for (const [x, y] of pixelPoints) {
      const ll = getLngLat(x, y);
      if (!ll) continue;
      polygon.push([ll.lng, ll.lat]);
    }
    setPixelPoints([]);
    if (polygon.length >= 3) onComplete(polygon);
  };

  const pathD =
    pixelPoints.length > 0
      ? 'M ' + pixelPoints.map((p) => `${p[0]},${p[1]}`).join(' L ')
      : '';

  return (
    <div
      ref={containerRef}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      className="absolute inset-0 z-20 cursor-crosshair touch-none"
      role="application"
      aria-label="Lasso selection — drag to select defects"
    >
      <svg className="h-full w-full" aria-hidden>
        {pathD ? (
          <path
            d={pathD}
            fill="rgba(250,204,21,0.15)"
            stroke="rgb(250,204,21)"
            strokeWidth={1.5}
            strokeDasharray="4 4"
          />
        ) : null}
      </svg>
    </div>
  );
}

/** Ray-casting point-in-polygon. `polygon` is an array of [lng, lat]. */
export function pointInPolygon(
  point: { lng: number; lat: number },
  polygon: Array<[number, number]>,
): boolean {
  const x = point.lng;
  const y = point.lat;
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const xi = polygon[i]![0];
    const yi = polygon[i]![1];
    const xj = polygon[j]![0];
    const yj = polygon[j]![1];
    const intersect =
      yi > y !== yj > y &&
      x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}
