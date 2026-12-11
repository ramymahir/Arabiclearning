<script lang="ts">
  import { page } from '$app/state';
</script>

<h1>{page.status === 404 ? 'الصفحة غير موجودة' : 'حدث خطأ'}</h1>
<p>{page.error?.message}</p>
<p><a href="/">العودة إلى عناوين اليوم</a></p>
