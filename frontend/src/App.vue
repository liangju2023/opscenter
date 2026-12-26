<script setup lang="ts">
import ServiceStatus from './views/ServiceStatus.vue'
</script>

<template>
  <header>
    <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#126551"/>
      <path d="M5 17h5l4-9 5 16 3-7h5" stroke="white" stroke-width="2.5" fill="none" stroke-linejoin="round"/>
    </svg>
    OpsCenter <span>运维中心</span>
  </header>
  <ServiceStatus />
</template>
