<script lang="ts">
  import StoryCard from '$lib/components/StoryCard.svelte';
  import { formatDate } from '$lib/labels';
  let { data } = $props();
  const ed = $derived(data.edition);
</script>

<svelte:head><title>عناوين اليوم — أخبار السودان الموثّقة</title></svelte:head>

<section class="head">
  <h1>عناوين اليوم</h1>
  <p class="muted">{formatDate(ed.date + 'T06:00:00Z')} · {ed.stories.length} خبراً مرتبة حسب تعدد المصادر والموثوقية والحداثة</p>
</section>

{#if ed.stories.length === 0}
  <p>لم تُنشر أخبار في هذه النسخة بعد.</p>
{:else}
  <ol class="list">
    {#each ed.stories as story (story.id)}
      <li><StoryCard {story} /></li>
    {/each}
  </ol>
{/if}

<style>
  .head h1 { margin-block: 8px 0; font-size: 1.5rem; }
  .head p { margin-block: 0 16px; }
  .list { list-style: none; padding: 0; margin: 0; display: grid; gap: var(--gap); }
</style>
