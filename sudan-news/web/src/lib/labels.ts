import type { Label } from './types';

// Mirrors pipeline/scoring/labels.yaml (spec §11 credibility chip)
export const LABELS: Record<Label, { ar: string; token: string }> = {
  well_corroborated: { ar: 'مؤكد من مصادر متعددة', token: 'green' },
  likely_reliable: { ar: 'موثوق على الأرجح', token: 'blue' },
  unverified: { ar: 'غير مؤكد', token: 'amber' },
  doubtful: { ar: 'مشكوك فيه', token: 'red' },
  debunked: { ar: 'مُفنَّد', token: 'red-outline' }
};

export const CRITERIA: Record<string, string> = {
  corroboration: 'تعدد المصادر',
  source_reliability: 'موثوقية المصادر',
  media: 'الصور',
  time: 'اتساق التوقيت',
  attribution: 'الإسناد',
  language: 'لغة التغطية',
  factcheck: 'تدقيق الحقائق'
};

export const CATEGORIES: Record<string, string> = {
  politics: 'سياسة', security: 'أمن', humanitarian: 'إنساني', economy: 'اقتصاد', health: 'صحة',
  regions: 'ولايات', international: 'دولي', other: 'أخرى'
};

const rtf = new Intl.RelativeTimeFormat('ar', { numeric: 'auto' });
export function relativeTime(iso: string, now = Date.now()): string {
  const mins = Math.round((new Date(iso).getTime() - now) / 60000);
  if (Math.abs(mins) < 60) return rtf.format(mins, 'minute');
  const hrs = Math.round(mins / 60);
  if (Math.abs(hrs) < 24) return rtf.format(hrs, 'hour');
  return rtf.format(Math.round(hrs / 24), 'day');
}

export function formatDate(iso: string): string {
  return new Intl.DateTimeFormat('ar', { dateStyle: 'full', timeZone: 'Africa/Khartoum' }).format(new Date(iso));
}
