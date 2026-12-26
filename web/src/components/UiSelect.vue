<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'

const props = defineProps({
  modelValue: { type: [String, Number, Boolean], default: '' },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: '请选择' },
  disabled: { type: Boolean, default: false },
  size: { type: String, default: 'md' },
  title: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'change'])

const open = ref(false)
const root = ref(null)
const menu = ref(null)

const normalized = computed(() =>
  props.options.map(o => (typeof o === 'object' && o !== null ? o : { label: String(o), value: o }))
)
const selectedLabel = computed(() => {
  const hit = normalized.value.find(o => o.value === props.modelValue)
  return hit ? hit.label : ''
})

function choose(opt) {
  if (opt.disabled) return
  emit('update:modelValue', opt.value)
  emit('change', opt.value)
  open.value = false
}

function onDocPointer(e) {
  if (root.value && !root.value.contains(e.target)) open.value = false
}
function onKey(e) {
  if (props.disabled) return
  if (e.key === 'Escape') { open.value = false; return }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    const enabled = normalized.value.filter(o => !o.disabled)
    if (!enabled.length) return
    if (!open.value) {
      open.value = true
      return
    }
    const idx = enabled.findIndex(o => o.value === props.modelValue)
    const step = e.key === 'ArrowUp' ? -1 : 1
    const next = idx < 0 ? (step > 0 ? 0 : enabled.length - 1) : (idx + step + enabled.length) % enabled.length
    choose(enabled[next])
  }
}
function scrollActive() {
  const el = menu.value?.querySelector('.ui-select-option.active')
  el?.scrollIntoView({ block: 'nearest' })
}
watch(open, v => { if (v) nextTick(scrollActive) })
onMounted(() => document.addEventListener('mousedown', onDocPointer))
onUnmounted(() => document.removeEventListener('mousedown', onDocPointer))
</script>

<template>
  <div ref="root" :class="['ui-select', `ui-select-${size}`, { open, disabled }]" :title="title">
    <button type="button" class="ui-select-trigger" :disabled="disabled" :aria-expanded="open"
      @click="open = !open" @keydown="onKey">
      <span :class="['ui-select-value', { placeholder: !selectedLabel }]">{{ selectedLabel || placeholder }}</span>
      <svg class="ui-select-caret" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
        <path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
    </button>
    <transition name="ui-select-pop">
      <div v-if="open" ref="menu" class="ui-select-menu" role="listbox">
        <button v-for="(opt, i) in normalized" :key="String(opt.value) + '_' + i" type="button"
          :class="['ui-select-option', { active: opt.value === modelValue, disabled: opt.disabled }]"
          :disabled="opt.disabled" role="option" :aria-selected="opt.value === modelValue"
          :title="opt.disabled ? (opt.title || opt.reason || '当前不可用') : (opt.title || '')"
          @click="choose(opt)">
          <span>{{ opt.label }}</span>
          <svg v-if="opt.value === modelValue" viewBox="0 0 16 16" width="13" height="13" aria-hidden="true">
            <path d="M3.5 8.5l3 3 6-6.5" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </button>
        <div v-if="!normalized.length" class="ui-select-empty">暂无选项</div>
      </div>
    </transition>
  </div>
</template>

<style scoped>
.ui-select { position: relative; display: inline-flex; min-width: 0; width: 100%; }
.ui-select-trigger {
  width: 100%; height: 32px; padding: 0 10px; display: flex; align-items: center; gap: 8px;
  border: 1px solid var(--line); border-radius: 7px; background: var(--card);
  color: var(--ink); font-size: 12.5px; text-align: left; cursor: pointer;
  transition: border-color .15s ease, background-color .15s ease, box-shadow .15s ease;
}
.ui-select-sm .ui-select-trigger { height: 26px; padding: 0 8px; font-size: 11.5px; border-radius: 6px; }
.ui-select-trigger:hover:not(:disabled) { border-color: var(--brand); }
.ui-select.open .ui-select-trigger { border-color: var(--brand); box-shadow: 0 0 0 3px var(--brand-soft); }
.ui-select.disabled .ui-select-trigger { opacity: .5; cursor: not-allowed; }
.ui-select-value { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ui-select-value.placeholder { color: var(--muted); }
.ui-select-caret { flex-shrink: 0; color: var(--muted); transition: transform .18s ease; }
.ui-select.open .ui-select-caret { transform: rotate(180deg); color: var(--brand); }
.ui-select-menu {
  position: absolute; top: calc(100% + 4px); left: 0; right: 0; min-width: 100%;
  max-height: 240px; overflow-y: auto; padding: 4px; z-index: 60;
  background: var(--card); border: 1px solid var(--line); border-radius: 9px; box-shadow: var(--shadow);
}
.ui-select-option {
  width: 100%; min-height: 32px; padding: 0 10px; display: flex; align-items: center; gap: 8px;
  border: 0; border-radius: 6px; background: transparent; color: var(--nav-ink);
  font-size: 12.5px; text-align: left; cursor: pointer;
  transition: background-color .12s ease, color .12s ease;
}
.ui-select-sm .ui-select-option { min-height: 28px; font-size: 11.5px; }
.ui-select-option > span { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ui-select-option:hover:not(:disabled) { background: var(--surface-hover); color: var(--ink); }
.ui-select-option.active { background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.ui-select-option.active svg { flex-shrink: 0; }
.ui-select-option.disabled { opacity: .4; cursor: not-allowed; }
.ui-select-empty { padding: 10px; text-align: center; font-size: 12px; color: var(--muted); }
.ui-select-pop-enter-active, .ui-select-pop-leave-active { transition: opacity .14s ease, transform .14s ease; }
.ui-select-pop-enter-from, .ui-select-pop-leave-to { opacity: 0; transform: translateY(-4px); }
</style>
