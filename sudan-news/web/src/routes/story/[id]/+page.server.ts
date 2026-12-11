import { error } from '@sveltejs/kit';
import { api } from '$lib/server/api';
import type { StoryDetail } from '$lib/types';

export const load = async ({ fetch, params, setHeaders }) => {
  if (!/^\d+$/.test(params.id)) error(404, 'غير موجود');
  const story = await api<StoryDetail>(fetch, `/v1/stories/${params.id}`);
  setHeaders({ 'cache-control': 'public, max-age=60' });
  return { story };
};
