'use client';

import { useMutation } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface OnboardCustomerPayload {
  org_name: string;
  slug: string;
  primary_email: string;
  primary_name?: string | null;
  lead_id?: number | null;
}

export interface OnboardCustomerResult {
  organization: { id: string; slug: string; name: string };
  primary_user_id: string;
  primary_user_email: string;
  invited: boolean;
  invite_error: string | null;
}

/** Staff: create a customer org + pending user + Clerk invite (POST /onboarding/customer). */
export function useOnboardCustomerMutation() {
  const api = useApiClient();
  return useMutation({
    mutationFn: async (input: OnboardCustomerPayload) => {
      const body: OnboardCustomerPayload = {
        org_name: input.org_name.trim(),
        slug: input.slug.trim(),
        primary_email: input.primary_email.trim(),
        primary_name: input.primary_name?.trim() || null,
        lead_id: input.lead_id ?? null,
      };
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST('/api/v1/onboarding/customer', { body });
      if (res.error) {
        const detail =
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          (res.error as any)?.detail ?? 'Failed to onboard customer';
        throw new Error(
          typeof detail === 'string' ? detail : 'Failed to onboard customer',
        );
      }
      return res.data as OnboardCustomerResult;
    },
  });
}

/** Turn a company name into a url-safe slug (matches the backend ^[a-z0-9-]+$ rule). */
export function slugify(name: string): string {
  return name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}
