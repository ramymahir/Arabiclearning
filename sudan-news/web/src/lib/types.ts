export type Label = 'well_corroborated' | 'likely_reliable' | 'unverified' | 'doubtful' | 'debunked';
export interface Localized { ar: string | null; en?: string | null }
export interface StoryCard {
  id: number; rank: number | null; headline: Localized; summary: Localized; category: string;
  first_seen_at: string; last_updated_at?: string; lead_image: { url: string } | null;
  sources: { total: number; independent: number };
  credibility: { score: number; label: Label };
}
export interface Edition { date: string; published_at: string | null; stories: StoryCard[] }
export interface Breakdown { criterion: string; weight: number; sub_score: number; reason: string | null }
export interface StoryDetail extends Omit<StoryCard, 'rank' | 'credibility' | 'sources'> {
  first_source: { id: number; name: string } | null;
  sources: { total: number; independent: number; items: { source: string; type: string; tier: string; url: string; title?: string; published_at: string | null }[] };
  credibility: { score: number; label: Label; review_status: string; capped: boolean; breakdown: Breakdown[]; updated_at: string | null };
}
