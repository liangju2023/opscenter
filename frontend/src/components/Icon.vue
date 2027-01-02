<script setup lang="ts">
defineProps<{ name: string; size?: number }>()
const paths: Record<string, string> = {
  package:'M3 7 12 2 21 7v10l-9 5-9-5ZM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5v4',
  branch:'M5 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4Zm14 0a2 2 0 1 1 0-4 2 2 0 0 1 0 4ZM5 21a2 2 0 1 1 0-4 2 2 0 0 1 0 4ZM5 7v10M19 7c0 8-14 3-14 10',
  shield: 'M12 2C9 4 6 5 3.5 5.5V11c0 5 3.5 8.5 8.5 11 5-2.5 8.5-6 8.5-11V5.5Q16 5 12 2Zm-4 10 2.5 2.5L16 9',
  bell: 'M6 9a6 6 0 0 1 12 0c0 5 2 6 2 8H4c0-2 2-3 2-8ZM10 20q2 2 4 0M12 2v1',
  rules: 'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 4h4v4H7Zm6 6h4v4h-4Zm-6 6h4v4H7Z',
  cpu: 'M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3m-6 14v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  memory: 'M2 6h20v11H2ZM6 10v3m4-3v3m4-3v3m4-3v3M5 17v2m4-2v2m6-2v2m4-2v2',
  disk: 'M3 13h18l-3-9H6ZM3 13v6a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-6M6.5 16.5H7m3 0h.5',
  traffic: 'M7 3v18m-4-4 4 4 4-4M17 21V3m-4 4 4-4 4 4',
  terminal: 'M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM7 9l3 3-3 3m6 0h4',
  folder: 'M2 6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2Z',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  upload: 'M12 16V3M7 8l5-5 5 5M4 15v5h16v-5',
  pencil: 'm4 15 12-12 5 5-12 12-6 1ZM13 6l5 5',
  user: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-1c0-7 16-7 16 0v1",
  key: "M5 10a6 6 0 1 1 9 5l-2 2H9v3H6v2H2v-5l5-5M16 7h.2",
  logout: "M10 3H4v18h6m-1-9h12m-5-5 5 5-5 5",
  plus: "M12 4v16M4 12h16",
  copy: "M8 8h13v13H8zM16 5V3H3v13h2",
  eye: "M2 12Q12-4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  hide: "m3 3 18 18M7 7q-3 2-5 5 6 9 14 6M10 5q6-1 12 7l-3 4",
  grid: 'M3 4a1 1 0 0 1 1-1h5v7H3ZM14 3h6a1 1 0 0 1 1 1v5h-7ZM3 15h7v6H4a1 1 0 0 1-1-1ZM15 14h6v6a1 1 0 0 1-1 1h-5Z',
  pulse: 'M2 12h5l3-9 4 18 3-9h5',
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v5l3 2',
  moon: 'M20.5 14A9 9 0 0 1 10 3.5a9 9 0 1 0 10.5 10.5Z',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  book: 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5Q17 3 12 6v14',
  external: 'M6 18 18 6M7 6h11v11',
  right: 'm9 6 6 6-6 6',
  left: 'm15 6-6 6 6 6',
  down: 'm6 9 6 6 6-6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  refresh: 'M20 10a8 8 0 0 0-14-3L3 10m0-6v6h6m-5 4a8 8 0 0 0 14 3l3-3m0 6v-6h-6',
  monitor: 'M4 3.5h16a1.5 1.5 0 0 1 1.5 1.5v10a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 15V5A1.5 1.5 0 0 1 4 3.5ZM12 17v3m-4 1h8',
  server: 'M4 3h16a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Zm0 11h16a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1Zm3-7.5h.5M7 17.5h.5',
  database: 'M20 6c0 4.5-16 4.5-16 0s16-4.5 16 0Zm-16 0v12c0 4.5 16 4.5 16 0V6M4 12c0 4.5 16 4.5 16 0',
  check: 'm5 12 4.5 4.5L19 7',
  alert: 'M12 6v7m0 4v.2',
  unknown: 'M8.5 9a3.5 3.5 0 1 1 5 3.2Q12 13 12 15m0 3v.2',
  close: 'm6 6 12 12M6 18 18 6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
  layers: 'm2 8 10-5 10 5-10 5ZM2 12l10 5 10-5M2 16l10 5 10-5',
}
</script>

<template>
  <svg :width="size || 18" :height="size || 18" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>
