'use client';

import { Upload } from 'lucide-react';
import { useRef } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { useScadaUploadMutation } from '@/hooks/use-correlation';
import { canEditData, useCurrentUser } from '@/hooks/use-current-user';
import { cn } from '@/lib/utils';

interface Props {
  siteId: string;
  variant?: 'default' | 'outline' | 'secondary';
  size?: 'default' | 'sm' | 'lg';
  className?: string;
  children?: React.ReactNode;
}

export function ScadaUploadButton({
  siteId,
  variant = 'default',
  size = 'default',
  className,
  children,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const mutation = useScadaUploadMutation(siteId);
  const { data: me } = useCurrentUser();

  const handleChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const result = await mutation.mutateAsync(file);
      toast.success(
        `Ingested ${result.rows_inserted} of ${result.rows_parsed} rows (${result.unique_assets} assets).`,
      );
      if (result.rows_skipped_unknown_asset > 0) {
        toast.warning(
          `${result.rows_skipped_unknown_asset} rows skipped — unknown asset refs: ${result.skipped_asset_ids
            .slice(0, 5)
            .join(', ')}${result.skipped_asset_ids.length > 5 ? '…' : ''}`,
        );
      }
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  // SCADA upload is a data write (admin/analyst/staff) — hide entirely for
  // read-only viewers/field techs.
  if (!canEditData(me)) return null;

  return (
    <>
      <input
        ref={inputRef}
        type="file"
        accept=".csv,text/csv"
        onChange={handleChange}
        className="hidden"
      />
      <Button
        variant={variant}
        size={size}
        onClick={() => inputRef.current?.click()}
        disabled={mutation.isPending}
        className={cn(className)}
      >
        <Upload className="h-4 w-4" />
        {children ?? (mutation.isPending ? 'Uploading…' : 'Upload SCADA CSV')}
      </Button>
    </>
  );
}
