import { env } from '$env/dynamic/private';
import { error } from '@sveltejs/kit';

const BASE = () => (env.API_URL ?? 'http://localhost:8000').replace(/\/$/, '');

export async function api<T>(fetchFn: typeof fetch, path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetchFn(`${BASE()}${path}`, { headers: { accept: 'application/json' } });
  } catch {
    error(503, 'الخدمة غير متاحة مؤقتاً');
  }
  if (res.status === 404) error(404, 'غير موجود');
  if (!res.ok) error(res.status, 'تعذر تحميل البيانات');
  return (await res.json()) as T;
}
