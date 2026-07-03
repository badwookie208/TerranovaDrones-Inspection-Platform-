import { useAuth } from '@clerk/clerk-expo';
import { useCallback, useEffect, useState } from 'react';

import { apiGet } from '@/lib/api';

export interface Site {
  id: string;
  name: string;
  vertical: string;
  capacity_mw: number | null;
  location_text: string | null;
}

interface Paginated<T> {
  items: T[];
  total: number;
}

/** The technician's assigned sites. GET /sites is field_tech-scoped by the
 * backend (P0.1 `visible_site_ids`), so this already returns only the sites
 * the signed-in tech may work. M3 will replace the network fetch with the
 * offline SQLite mirror. */
export function useAssignedSites() {
  const { getToken } = useAuth();
  const [sites, setSites] = useState<Site[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const token = await getToken();
      const data = await apiGet<Paginated<Site>>(
        '/api/v1/sites?page=1&page_size=200',
        token,
      );
      setSites(data.items);
    } catch {
      setError('Could not load your sites. Pull down to retry.');
    } finally {
      setLoading(false);
    }
  }, [getToken]);

  useEffect(() => {
    void load();
  }, [load]);

  return { sites, loading, error, refresh: load };
}
