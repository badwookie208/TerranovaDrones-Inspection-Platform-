'use client';

import { useState } from 'react';

import { cn } from '@/lib/utils';

interface Slide {
  label: string;
  url: string | null;
}

export function ImageSwiper({ slides }: { slides: Slide[] }) {
  const [index, setIndex] = useState(0);
  const filtered = slides.filter((s) => s.url !== null);

  if (filtered.length === 0) {
    return (
      <div className="flex aspect-[4/3] w-full items-center justify-center rounded-md border border-border bg-muted/30 text-xs text-muted-foreground">
        no images for this defect
      </div>
    );
  }

  const safeIndex = Math.min(index, filtered.length - 1);
  const active = filtered[safeIndex]!;

  const onPrev = () =>
    setIndex((i) => (i - 1 + filtered.length) % filtered.length);
  const onNext = () => setIndex((i) => (i + 1) % filtered.length);

  return (
    <div className="space-y-2">
      <div className="relative aspect-[4/3] w-full overflow-hidden rounded-md border border-border bg-black">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={active.url!}
          alt={active.label}
          className="h-full w-full object-contain"
        />
        {filtered.length > 1 ? (
          <>
            <button
              onClick={onPrev}
              aria-label="Previous image"
              className="absolute left-1 top-1/2 h-11 w-11 -translate-y-1/2 rounded-full bg-black/40 text-white"
            >
              ‹
            </button>
            <button
              onClick={onNext}
              aria-label="Next image"
              className="absolute right-1 top-1/2 h-11 w-11 -translate-y-1/2 rounded-full bg-black/40 text-white"
            >
              ›
            </button>
          </>
        ) : null}
        <div className="absolute bottom-1 left-1 rounded-full bg-black/60 px-2 py-0.5 text-[10px] uppercase tracking-wider text-white">
          {active.label}
        </div>
      </div>
      {filtered.length > 1 ? (
        <div className="flex justify-center gap-1.5" role="tablist">
          {filtered.map((_, i) => (
            <button
              key={i}
              onClick={() => setIndex(i)}
              className={cn(
                'h-2 w-2 rounded-full',
                i === safeIndex ? 'bg-foreground' : 'bg-muted',
              )}
              aria-label={`Image ${i + 1}`}
              aria-current={i === safeIndex}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}
