<script setup>
defineProps({name:String})
const paths={
 home:'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z',
 market:'M3 7h18l-2-4H5ZM4 7v14h16V7M9 21v-8h6v8M3 7v3a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0V7',
 tasks:'M9 5H5v16h14V5h-4M9 3h6v4H9ZM8 12l2 2 5-4M8 18h8',
 wallet:'M20 8V5H4a1 1 0 0 1 0-2h14v2M4 5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h17V8H4m17 5h-6v4h6',
 notifications:'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4',
 help:'M9 9a3 3 0 0 1 6 0c0 2-3 2-3 4m0 4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
 account:'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21v-2a8 8 0 0 1 16 0v2',
 refresh:'M20 7v5h-5M4 17v-5h5M6 6a8 8 0 0 1 14 6M4 12a8 8 0 0 0 14 6',
 clock:'M12 8v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
 expandMenu:'M3 4h18v16H3ZM8 4v16m5-12 4 4-4 4',
 collapseMenu:'M3 4h18v16H3ZM8 4v16m9-12-4 4 4 4',
 logout:'M10 3H4v18h6M9 12h12m-4-4 4 4-4 4',
}
</script>
<template><svg class="app-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="paths[name] || paths.tasks"/></svg></template>
