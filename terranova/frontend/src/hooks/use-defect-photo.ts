'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';

export function useDefectPhotoUploadMutation(defectId: string, siteId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const baseUrl =
        process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
      const devBypass = process.env.NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true';
      let token: string | null = null;
      if (devBypass) {
        const email = localStorage.getItem('terranova:dev_user_email');
        token = email ? `dev-${email}` : null;
      } else {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const w = window as any;
        token = (await w.Clerk?.session?.getToken?.()) ?? null;
      }
      const form = new FormData();
      form.append('file', file, file.name);

      const r = await fetch(`${baseUrl}/api/v1/defects/${defectId}/photos`, {
        method: 'POST',
        body: form,
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!r.ok) {
        throw new Error(`Photo upload failed (${r.status}): ${(await r.text()).slice(0, 200)}`);
      }
      return r.json();
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['defects', 'by-site', siteId] });
    },
  });
}
