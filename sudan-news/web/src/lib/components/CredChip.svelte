<script lang="ts">
  import { LABELS } from '$lib/labels';
  import type { Label } from '$lib/types';
  let { label, score, href = null }: { label: Label; score: number; href?: string | null } = $props();
  const meta = $derived(LABELS[label]);
</script>

<!-- Chip always shows text, never colour alone (spec §11). -->
{#if href}
  <a class="chip {meta.token}" {href} aria-label="التقييم: {meta.ar}، {Math.round(score)} من 100 — عرض التفاصيل">
    <span class="dot" aria-hidden="true"></span>{meta.ar}<span class="score">{Math.round(score)}</span>
  </a>
{:else}
  <span class="chip {meta.token}"><span class="dot" aria-hidden="true"></span>{meta.ar}<span class="score">{Math.round(score)}</span></span>
{/if}

<style>
  .chip { display: inline-flex; align-items: center; gap: 6px; padding-block: 4px; padding-inline: 10px;
    border-radius: 999px; font-size: 0.8125rem; font-weight: 600; text-decoration: none; min-block-size: 32px; }
  .dot { inline-size: 8px; block-size: 8px; border-radius: 50%; background: currentColor; }
  .score { font-variant-numeric: tabular-nums; opacity: 0.8; font-weight: 500; }
  .green { color: var(--green); background: var(--green-bg); }
  .blue { color: var(--blue); background: var(--blue-bg); }
  .amber { color: var(--amber); background: var(--amber-bg); }
  .red { color: var(--red); background: var(--red-bg); }
  .red-outline { color: var(--red); border: 1.5px solid var(--red); background: transparent; }
</style>
