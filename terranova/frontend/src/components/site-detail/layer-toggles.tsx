'use client';

import { Layers } from 'lucide-react';

import { cn } from '@/lib/utils';

export type BaseLayer = 'satellite' | 'thermal' | 'rgb';

const LABELS: Record<BaseLayer, string> = {
  satellite: 'Satellite',
  thermal: 'Thermal',
  rgb: 'RGB',
};

interface Props {
  active: BaseLayer;
  thermalAvailable: boolean;
  rgbAvailable: boolean;
  onChange: (layer: BaseLayer) => void;
}

export function LayerToggles({
  active,
  thermalAvailable,
  rgbAvailable,
  onChange,
}: Props) {
  const opts: Array<{ key: BaseLayer; disabled: boolean }> = [
    { key: 'satellite', disabled: false },
    { key: 'thermal', disabled: !thermalAvailable },
    { key: 'rgb', disabled: !rgbAvailable },
  ];

  return (
    <div className="rounded-md border border-border/60 bg-background/80 p-2 backdrop-blur shadow-sm">
      <div className="mb-1 flex items-center gap-1 text-[10px] uppercase tracking-wider text-muted-foreground">
        <Layers className="h-3 w-3" />
        Base layer
      </div>
      <div className="flex flex-col gap-1">
        {opts.map(({ key, disabled }) => (
          <button
            key={key}
            disabled={disabled}
            onClick={() => onChange(key)}
            className={cn(
              'rounded px-2 py-1 text-left text-xs',
              active === key && 'bg-primary text-primary-foreground',
              active !== key && !disabled && 'hover:bg-muted',
              disabled && 'cursor-not-allowed opacity-40',
            )}
            title={
              disabled
                ? 'No orthomosaic available for this inspection'
                : undefined
            }
          >
            {LABELS[key]}
          </button>
        ))}
      </div>
    </div>
  );
}
