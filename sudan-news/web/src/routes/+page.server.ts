import { api } from '$lib/server/api';
import type { Edition } from '$lib/types';

export const load = async ({ fetch, setHeaders }) => {
  const edition = await api<Edition>(fetch, '/v1/editions/today');
  setHeaders({ 'cache-control': 'public, max-age=60' });
  return { edition };
};
