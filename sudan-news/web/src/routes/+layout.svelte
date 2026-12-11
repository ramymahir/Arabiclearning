<script lang="ts">
  import '../app.css';
  let { children } = $props();
</script>

<header>
  <div class="container bar">
    <a href="/" class="brand">أخبار السودان <span>الموثّقة</span></a>
    <span class="muted">نسخة تجريبية</span>
  </div>
</header>
<main class="container">
  {@render children()}
</main>
<footer class="container muted">
  تُجمع الأخبار آلياً من مصادر متعددة ويُقيَّم كل خبر وفق معايير معلنة. نعرض العنوان وملخصنا ورابط المصدر فقط.
</footer>

<style>
  header { background: var(--brand); color: #fff; position: sticky; inset-block-start: 0; z-index: 10; }
  .bar { display: flex; align-items: center; justify-content: space-between; min-block-size: 56px; }
  .brand { font-weight: 700; font-size: 1.125rem; text-decoration: none; }
  .brand span { font-weight: 400; opacity: 0.85; }
  header .muted { color: #cfe0e0; }
  main { padding-block: 16px 32px; }
  footer { padding-block: 24px 40px; border-block-start: 1px solid var(--line); }
</style>
