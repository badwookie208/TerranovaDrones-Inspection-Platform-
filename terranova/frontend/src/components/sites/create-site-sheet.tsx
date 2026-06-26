'use client';

import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { useCreateSiteMutation } from '@/hooks/use-sites';

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const VERTICAL_OPTIONS: { value: 'solar' | 'substation'; label: string }[] = [
  { value: 'solar', label: 'Solar PV' },
  { value: 'substation', label: 'Substation' },
];

export function CreateSiteSheet({ open, onOpenChange }: Props) {
  const [name, setName] = useState('');
  const [vertical, setVertical] = useState<'solar' | 'substation'>('solar');
  const [capacityMw, setCapacityMw] = useState('');
  const [moduleCount, setModuleCount] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const mutation = useCreateSiteMutation();
  const submitting = mutation.isPending;

  const reset = () => {
    setName('');
    setVertical('solar');
    setCapacityMw('');
    setModuleCount('');
    setErrorMsg(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    const cap = capacityMw.trim() ? Number(capacityMw) : null;
    const mods = moduleCount.trim() ? Number(moduleCount) : null;
    if (cap !== null && Number.isNaN(cap)) {
      setErrorMsg('Capacity must be a number.');
      return;
    }
    if (mods !== null && Number.isNaN(mods)) {
      setErrorMsg('Module count must be a whole number.');
      return;
    }

    try {
      await mutation.mutateAsync({
        name: name.trim(),
        vertical,
        capacity_mw: cap,
        module_count: mods,
      });
      reset();
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unknown error.');
    }
  };

  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        if (!next) reset();
        onOpenChange(next);
      }}
    >
      <SheetContent side="right" data-testid="create-site-sheet">
        <SheetHeader>
          <SheetTitle>New site</SheetTitle>
          <SheetDescription>
            Add a solar or substation site to your portfolio.
          </SheetDescription>
        </SheetHeader>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="site-name">Name</Label>
            <Input
              id="site-name"
              data-testid="site-name-input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={255}
              placeholder="e.g. Permian Block A"
              disabled={submitting}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="site-vertical">Vertical</Label>
            <select
              id="site-vertical"
              data-testid="site-vertical-select"
              value={vertical}
              onChange={(e) => setVertical(e.target.value as 'solar' | 'substation')}
              disabled={submitting}
              className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
            >
              {VERTICAL_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="site-capacity">Capacity (MW)</Label>
            <Input
              id="site-capacity"
              data-testid="site-capacity-input"
              type="number"
              step="0.01"
              min="0"
              value={capacityMw}
              onChange={(e) => setCapacityMw(e.target.value)}
              placeholder="50"
              disabled={submitting}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="site-modules">Module count</Label>
            <Input
              id="site-modules"
              data-testid="site-modules-input"
              type="number"
              step="1"
              min="0"
              value={moduleCount}
              onChange={(e) => setModuleCount(e.target.value)}
              placeholder="100000"
              disabled={submitting}
            />
          </div>

          {errorMsg ? (
            <div
              role="alert"
              data-testid="create-site-error"
              className="rounded-md border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive"
            >
              {errorMsg}
            </div>
          ) : null}

          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => onOpenChange(false)}
              disabled={submitting}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              data-testid="create-site-submit"
              disabled={submitting || !name.trim()}
            >
              {submitting ? 'Creating…' : 'Create site'}
            </Button>
          </div>
        </form>
      </SheetContent>
    </Sheet>
  );
}
