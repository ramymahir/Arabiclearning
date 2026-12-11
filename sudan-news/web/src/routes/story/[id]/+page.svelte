<script lang="ts">
  import CredChip from '$lib/components/CredChip.svelte';
  import { CATEGORIES, CRITERIA, LABELS, relativeTime } from '$lib/labels';
  let { data } = $props();
  const s = $derived(data.story);
  const TIER: Record<string, string> = { A: 'فئة أ', B: 'فئة ب', C: 'فئة ج' };
  function host(u: string) { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return u; } }
</script>

<svelte:head>
  <title>{s.headline.ar} — أخبار السودان الموثّقة</title>
  <meta name="description" content={s.summary.ar ?? ''} />
</svelte:head>

<a href="/" class="back muted">→ عناوين اليوم</a>

<article>
  <p class="muted">{CATEGORIES[s.category] ?? s.category} · أول رصد <time datetime={s.first_seen_at}>{relativeTime(s.first_seen_at)}</time>
    {#if s.first_source} · أول من نشر: {s.first_source.name}{/if}</p>
  <h1>{s.headline.ar}</h1>
  {#if s.lead_image}<img src={s.lead_image.url} alt="" width="640" height="360" />{/if}
  {#if s.summary.ar}<p class="summary">{s.summary.ar}</p>{/if}

  <section id="score" class="panel">
    <div class="row">
      <h2>تقييم الموثوقية</h2>
      <CredChip label={s.credibility.label} score={s.credibility.score} />
    </div>
    <p class="muted">{LABELS[s.credibility.label].ar}: {Math.round(s.credibility.score)} من 100، بناءً على {s.sources.independent} مصدر مستقل من أصل {s.sources.total}.</p>
    {#if s.credibility.capped}
      <p class="cap">نُشر الخبر من مصدر مستقل واحد فقط، لذلك لا يتجاوز تقييمه 59 حتى تؤكده مصادر أخرى.</p>
    {/if}
    <details>
      <summary class="tap">كيف حُسب التقييم؟</summary>
      <ul class="criteria">
        {#each s.credibility.breakdown as b (b.criterion)}
          <li>
            <div class="row"><strong>{CRITERIA[b.criterion] ?? b.criterion}</strong><span class="muted">الوزن {b.weight}</span></div>
            <div class="bar" role="meter" aria-valuemin="0" aria-valuemax="1" aria-valuenow={b.sub_score}
                 aria-label="{CRITERIA[b.criterion] ?? b.criterion}: {Math.round(b.sub_score * 100)}٪">
              <span style="inline-size: {b.sub_score * 100}%"></span>
            </div>
            {#if b.reason}<p class="muted reason">{b.reason}</p>{/if}
          </li>
        {/each}
      </ul>
    </details>
  </section>

  <section class="panel">
    <h2>المصادر ({s.sources.total})</h2>
    <ul class="sources">
      {#each s.sources.items as item (item.url)}
        <li>
          <div class="row"><strong>{item.source}</strong><span class="muted">{TIER[item.tier] ?? item.tier}</span></div>
          {#if item.title}<a href={item.url} rel="noopener nofollow" target="_blank">{item.title}</a>{/if}
          <p class="muted">{host(item.url)}{#if item.published_at} · {relativeTime(item.published_at)}{/if}</p>
        </li>
      {/each}
    </ul>
  </section>
</article>

<style>
  .back { display: inline-block; padding-block: 8px; text-decoration: none; }
  h1 { font-size: 1.5rem; line-height: 1.45; margin-block: 4px 12px; }
  h2 { font-size: 1.0625rem; margin: 0; }
  img { inline-size: 100%; block-size: auto; border-radius: var(--radius); }
  .summary { font-size: 1.0625rem; }
  .panel { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 16px; margin-block: 16px; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .cap { background: var(--amber-bg); color: var(--amber); padding: 8px 12px; border-radius: 8px; font-size: 0.9rem; }
  summary { cursor: pointer; font-weight: 600; display: flex; align-items: center; }
  .criteria, .sources { list-style: none; padding: 0; margin: 8px 0 0; display: grid; gap: 14px; }
  .bar { block-size: 8px; background: var(--line); border-radius: 4px; overflow: hidden; margin-block: 6px 2px; }
  .bar span { display: block; block-size: 100%; background: var(--brand); }
  .reason { margin: 0; }
  .sources a { display: block; }
  .sources p { margin: 0; }
</style>
