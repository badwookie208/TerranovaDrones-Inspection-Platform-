'use client';

import { useEffect, useState } from 'react';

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
import {
  useCreateSiteMutation,
  useUpdateSiteMutation,
  type GeoPoint,
  type SiteRead,
} from '@/hooks/use-sites';

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** When provided, the sheet edits this site instead of creating a new one. */
  site?: SiteRead | null;
}

const VERTICAL_OPTIONS: { value: 'solar' | 'substation'; label: string }[] = [
  { value: 'solar', label: 'Solar PV' },
  { value: 'substation', label: 'Substation' },
];

/** Create or edit a site. Edit mode (when `site` is passed) pre-fills the form
 * and PATCHes. Location is captured as a free-text address plus latitude /
 * longitude — the lat/lng centroid is what the maps (web + mobile field app)
 * center on, so a site without coordinates renders no map. */
export function SiteSheet({ open, onOpenChange, site }: Props) {
  const isEdit = !!site;
  const [name, setName] = useState('');
  const [vertical, setVertical] = useState<'solar' | 'substation'>('solar');
  const [capacityMw, setCapacityMw] = useState('');
  const [moduleCount, setModuleCount] = useState('');
  const [locationText, setLocationText] = useState('');
  const [lat, setLat] = useState('');
  const [lng, setLng] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const createMutation = useCreateSiteMutation();
  const updateMutation = useUpdateSiteMutation();
  const submitting = createMutation.isPending || updateMutation.isPending;

  // Load the site's values into the form whenever the sheet opens for editing.
  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    if (site) {
      setName(site.name);
      setVertical(site.vertical === 'substation' ? 'substation' : 'solar');
      setCapacityMw(site.capacity_mw != null ? String(site.capacity_mw) : '');
      setModuleCount(site.module_count != null ? String(site.module_count) : '');
      setLocationText(site.location_text ?? '');
      setLat(site.centroid ? String(site.centroid.lat) : '');
      setLng(site.centroid ? String(site.centroid.lng) : '');
    } else {
      setName('');
      setVertical('solar');
      setCapacityMw('');
      setModuleCount('');
      setLocationText('');
      setLat('');
      setLng('');
    }
  }, [open, site]);

  const parseCentroid = (): GeoPoint | null | undefined => {
    const latStr = lat.trim();
    const lngStr = lng.trim();
    if (!latStr && !lngStr) return null; // both blank → clear/none
    if (!latStr || !lngStr) return undefined; // only one → invalid
    const latNum = Number(latStr);
    const lngNum = Number(lngStr);
    if (Number.isNaN(latNum) || Number.isNaN(lngNum)) return undefined;
    if (latNum < -90 || latNum > 90 || lngNum < -180 || lngNum > 180)
      return undefined;
    return { lat: latNum, lng: lngNum };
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
    const centroid = parseCentroid();
    if (centroid === undefined) {
      setErrorMsg(
        'Enter both latitude (−90…90) and longitude (−180…180), or leave both blank.',
      );
      return;
    }

    try {
      if (site) {
        await updateMutation.mutateAsync({
          siteId: site.id,
          name: name.trim(),
          vertical,
          capacity_mw: cap,
          module_count: mods,
          location_text: locationText.trim() || null,
          centroid,
        });
      } else {
        await createMutation.mutateAsync({
          name: name.trim(),
          vertical,
          capacity_mw: cap,
          module_count: mods,
          location_text: locationText.trim() || null,
          centroid,
        });
      }
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unknown error.');
    }
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" data-testid="create-site-sheet">
        <SheetHeader>
          <SheetTitle>{isEdit ? 'Edit site' : 'New site'}</SheetTitle>
          <SheetDescription>
            {isEdit
              ? 'Update this site’s details and location.'
              : 'Add a solar or substation site to your portfolio.'}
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
            <Label htmlFor="site-location">Location (address / description)</Label>
            <Input
              id="site-location"
              data-testid="site-location-input"
              value={locationText}
              onChange={(e) => setLocationText(e.target.value)}
              maxLength={512}
              placeholder="e.g. Midland County, TX"
              disabled={submitting}
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="site-lat">Latitude</Label>
              <Input
                id="site-lat"
                data-testid="site-lat-input"
                type="number"
                step="any"
                min="-90"
                max="90"
                value={lat}
                onChange={(e) => setLat(e.target.value)}
                placeholder="31.9"
                disabled={submitting}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="site-lng">Longitude</Label>
              <Input
                id="site-lng"
                data-testid="site-lng-input"
                type="number"
                step="any"
                min="-180"
                max="180"
                value={lng}
                onChange={(e) => setLng(e.target.value)}
                placeholder="-102.1"
                disabled={submitting}
              />
            </div>
          </div>
          <p className="text-xs text-muted-foreground">
            Coordinates place the site on the map (web + field app). Leave both
            blank if unknown.
          </p>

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
              {submitting
                ? isEdit
                  ? 'Saving…'
                  : 'Creating…'
                : isEdit
                  ? 'Save changes'
                  : 'Create site'}
            </Button>
          </div>
        </form>
      </SheetContent>
    </Sheet>
  );
}

/** Back-compat alias — the page historically imported CreateSiteSheet. */
export const CreateSiteSheet = SiteSheet;
