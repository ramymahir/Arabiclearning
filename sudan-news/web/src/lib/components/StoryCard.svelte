<script lang="ts">
  import CredChip from './CredChip.svelte';
  import { CATEGORIES, relativeTime } from '$lib/labels';
  import type { StoryCard } from '$lib/types';
  let { story }: { story: StoryCard } = $props();
</script>

<article class="card">
  {#if story.lead_image}
    <img src={story.lead_image.url} alt="" loading="lazy" decoding="async" width="640" height="360" />
  {/if}
  <div class="meta muted">
    <span>{CATEGORIES[story.category] ?? story.category}</span>
    <span aria-hidden="true">·</span>
    <time datetime={story.first_seen_at}>{relativeTime(story.first_seen_at)}</time>
  </div>
  <h2><a href="/story/{story.id}">{story.headline.ar}</a></h2>
  {#if story.summary.ar}<p class="summary">{story.summary.ar}</p>{/if}
  <div class="foot">
    <CredChip label={story.credibility.label} score={story.credibility.score} href="/story/{story.id}#score" />
    <span class="badge" title="المصادر المستقلة / إجمالي المصادر">
      {story.sources.independent} مستقل / {story.sources.total} مصادر
    </span>
  </div>
</article>

<style>
  .card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 16px; }
  img { inline-size: 100%; block-size: auto; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 8px; margin-block-end: 10px; background: var(--line); }
  .meta { display: flex; gap: 6px; }
  h2 { font-size: 1.125rem; line-height: 1.5; margin-block: 4px 6px; }
  h2 a { text-decoration: none; }
  h2 a:hover { text-decoration: underline; }
  .summary { margin: 0 0 12px; color: #33393f; display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .foot { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; justify-content: space-between; }
  .badge { font-size: 0.8125rem; color: var(--muted); border: 1px solid var(--line); border-radius: 999px; padding-block: 4px; padding-inline: 10px; }
</style>
