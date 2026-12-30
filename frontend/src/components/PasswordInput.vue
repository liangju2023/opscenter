<script setup lang="ts">
import { ref } from 'vue'
import Icon from './Icon.vue'
const model = defineModel<string>({ required: true })
defineProps<{ label: string; current?: boolean }>()
const visible = ref(false)
</script>
<template>
  <label class="field">{{ label }}
    <span class="input-shell">
      <input v-model="model" :type="visible ? 'text' : 'password'" :minlength="current ? 1 : 12" maxlength="128"
        :placeholder="current ? '请输入密码' : '至少 12 个字符'" :autocomplete="current ? 'current-password' : 'new-password'"
        :aria-label="label" required />
      <button class="icon-btn" type="button" :aria-label="visible ? '隐藏密码' : '显示密码'" @click="visible=!visible">
        <Icon :name="visible ? 'hide' : 'eye'"/>
      </button>
    </span>
  </label>
</template>
