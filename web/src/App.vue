<script setup>
import { ref, onMounted, onUnmounted, computed, nextTick, watch } from 'vue'
import { api } from './api.js'
import UiSelect from './components/UiSelect.vue'

// ---- 分组导航（iOS 风格线性图标）----
const navGroups = [
  { title: '工作区', items: [
    { id: 'overview', label: '总览', icon: 'grid' },
    { id: 'library', label: '作品库', icon: 'photo' },
    { id: 'creator', label: '创作', icon: 'pen' },
  ]},
  { title: '生产流程', items: [
    { id: 'collector', label: '数据采集', icon: 'download' },
    { id: 'pipeline', label: '定稿', icon: 'sparkles' },
    { id: 'uploader', label: '上传', icon: 'upload' },
  ]},
  { title: '系统', items: [
    { id: 'jobs', label: '任务', icon: 'list' },
    { id: 'settings', label: '设置', icon: 'gear' },
  ]},
]

const navIconPaths = {
  grid: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.6"/>',
  photo: '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="M20.5 15.5l-5.2-5-6.3 6.5-2.2-2.2L3.5 17.5"/>',
  pen: '<path d="M4 20l4.3-.9L19.8 7.6a2.1 2.1 0 0 0-3-3L5.3 16.1 4 20z"/><path d="M14.3 6.1l3.6 3.6"/>',
  download: '<path d="M12 3.5v11"/><path d="M7.5 10.5L12 15l4.5-4.5"/><path d="M4.5 19.5h15"/>',
  sparkles: '<path d="M11 3.5l1.7 4.8L17.5 10l-4.8 1.7L11 16.5l-1.7-4.8L4.5 10l4.8-1.7L11 3.5z"/><path d="M18.5 15.5l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7.7-2z"/>',
  upload: '<path d="M12 15.5v-11"/><path d="M7.5 9L12 4.5 16.5 9"/><path d="M4.5 19.5h15"/>',
  list: '<path d="M8.5 6.5h11M8.5 12h11M8.5 17.5h11"/><circle cx="4.5" cy="6.5" r="1.1"/><circle cx="4.5" cy="12" r="1.1"/><circle cx="4.5" cy="17.5" r="1.1"/>',
  gear: '<circle cx="12" cy="12" r="3.1"/><path d="M19.4 15a1.5 1.5 0 0 0 .3 1.7l.1.1a1.9 1.9 0 1 1-2.7 2.7l-.1-.1a1.5 1.5 0 0 0-1.7-.3 1.5 1.5 0 0 0-.9 1.4v.2a1.9 1.9 0 1 1-3.8 0v-.1a1.5 1.5 0 0 0-1-1.4 1.5 1.5 0 0 0-1.7.3l-.1.1a1.9 1.9 0 1 1-2.7-2.7l.1-.1a1.5 1.5 0 0 0 .3-1.7 1.5 1.5 0 0 0-1.4-.9H3.2a1.9 1.9 0 1 1 0-3.8h.2a1.5 1.5 0 0 0 1.4-1 1.5 1.5 0 0 0-.3-1.7l-.1-.1a1.9 1.9 0 1 1 2.7-2.7l.1.1a1.5 1.5 0 0 0 1.7.3h.1a1.5 1.5 0 0 0 .9-1.4V3.2a1.9 1.9 0 1 1 3.8 0v.2a1.5 1.5 0 0 0 .9 1.4 1.5 1.5 0 0 0 1.7-.3l.1-.1a1.9 1.9 0 1 1 2.7 2.7l-.1.1a1.5 1.5 0 0 0-.3 1.7v.1a1.5 1.5 0 0 0 1.4.9h.2a1.9 1.9 0 1 1 0 3.8h-.2a1.5 1.5 0 0 0-1.4.9z"/>',
}
function navIconSvg(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${navIconPaths[name] || ''}</svg>`
}

// 顶栏与品牌区统一线性图标（尺寸/基线一致，避免字符图标错位）
const uiIconPaths = {
  music: '<path d="M9 17.5V5l11-2v12.5"/><circle cx="6" cy="17.5" r="3"/><circle cx="17" cy="15.5" r="3"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2.5 12h2M19.5 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8.2 8.2 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4.5V11h-6.5"/>',
  minimize: '<path d="M5 12h14"/>',
  maximize: '<rect x="5.5" y="5.5" width="13" height="13" rx="1.5"/>',
  restore: '<rect x="4.5" y="8" width="11.5" height="11.5" rx="1.5"/><path d="M8 8V5.5A1.5 1.5 0 0 1 9.5 4h9A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H16"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
}
function uiIconSvg(name, size = 16) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${uiIconPaths[name] || ''}</svg>`
}

// 播放器线性图标（与全站 iOS 风格图标同源）
const playerIconPaths = {
  play: '<path d="M8 5.5l10.5 6.5L8 18.5V5.5z"/>',
  pause: '<path d="M9 5.5v13M15 5.5v13"/>',
  prev: '<path d="M6 5.5v13"/><path d="M18.5 6.5L9 12l9.5 5.5V6.5z"/>',
  next: '<path d="M18 5.5v13"/><path d="M5.5 6.5L15 12l-9.5 5.5V6.5z"/>',
  shuffle: '<path d="M4 6.5h3.2c2.4 0 3.4 2.2 4.8 5.5s2.4 5.5 4.8 5.5H20"/><path d="M17 15l3 2.5-3 2.5"/><path d="M4 17.5h3.2c1.2 0 2.1-.5 2.9-1.6"/><path d="M14.4 8.4c.7-.9 1.5-1.9 2.4-1.9H20"/><path d="M17 4l3 2.5L17 9"/>',
  repeat: '<path d="M17 3.5l3 3-3 3"/><path d="M4 11V9.5A3 3 0 0 1 7 6.5h13"/><path d="M7 20.5l-3-3 3-3"/><path d="M20 13v1.5a3 3 0 0 1-3 3H4"/>',
  volume: '<path d="M4.5 9.5h3.2L12 6v12l-4.3-3.5H4.5v-5z"/><path d="M15.5 9.5a3.5 3.5 0 0 1 0 5"/><path d="M18 7a7 7 0 0 1 0 10"/>',
  mute: '<path d="M4.5 9.5h3.2L12 6v12l-4.3-3.5H4.5v-5z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
}
function playerIconSvg(name, size = 17, filled = false) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="${filled ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${playerIconPaths[name] || ''}</svg>`
}

// 全站功能按钮线性图标：与侧栏 / 播放器图标同源
const actIconPaths = {
  refresh: uiIconPaths.refresh,
  close: uiIconPaths.close,
  gear: navIconPaths.gear,
  download: navIconPaths.download,
  upload: navIconPaths.upload,
  eye: '<path d="M2.5 12s3.6-6.2 9.5-6.2 9.5 6.2 9.5 6.2-3.6 6.2-9.5 6.2S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  edit: navIconPaths.pen,
  trash: '<path d="M4.5 7h15"/><path d="M9.5 7V4.8h5V7"/><path d="M6.5 7l.9 12.2h9.2L17.5 7"/><path d="M10.2 10.5v5.8M13.8 10.5v5.8"/>',
  check: '<path d="M4.5 12.5l4.5 4.5L19.5 6.5"/>',
  checkAll: '<path d="M3 12.5l3.5 3.5L13 9"/><path d="M11 13.5l2.2 2.2L21 7.5"/>',
  play: playerIconPaths.play,
  pause: playerIconPaths.pause,
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  user: '<circle cx="12" cy="8.2" r="3.5"/><path d="M4.5 20c.8-3.6 3.7-5.5 7.5-5.5s6.7 1.9 7.5 5.5"/>',
  folder: '<path d="M3.5 7.5A2 2 0 0 1 5.5 5.5h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-10z"/>',
  search: '<circle cx="10.8" cy="10.8" r="6.3"/><path d="M15.5 15.5l4.5 4.5"/>',
  window: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9h17"/>',
  list: navIconPaths.list,
  log: '<path d="M6 3.5h9.5L19 7v13.5H6z"/><path d="M15.5 3.5V7H19"/><path d="M9 11h7M9 14.5h7M9 18h4.5"/>',
  warn: '<path d="M12 3.5L21 19.5H3L12 3.5z"/><path d="M12 9.5v4.5"/><circle cx="12" cy="16.8" r=".8" fill="currentColor" stroke="none"/>',
}
function actIconSvg(name, size = 15) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${actIconPaths[name] || ''}</svg>`
}

const currentView = ref('overview')
// 全站骨架屏：首次启动与切换平台时展示结构占位，避免空白与闪跳
const bootLoading = ref(true)
const playbackLoading = ref(false)
const worksLoading = ref(false)
const accountsLoading = ref(false)
const logLoading = ref(false)
const sidebarCollapsed = ref(localStorage.getItem('mw_sidebar_collapsed') === '1')
function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  localStorage.setItem('mw_sidebar_collapsed', sidebarCollapsed.value ? '1' : '0')
}

// ---- 桌面窗口控制与夜间护眼模式 ----
const isDesktop = ref(false)
const isMaximized = ref(false)
const nightMode = ref(localStorage.getItem('mw_theme') === 'night')
let themeReady = false
let themeTransitionTimer = null
function applyTheme(theme, animate) {
  const root = document.documentElement
  if (root.dataset.theme === theme) return
  if (animate && !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    root.classList.add('theme-transition')
    if (themeTransitionTimer) clearTimeout(themeTransitionTimer)
    themeTransitionTimer = setTimeout(() => {
      root.classList.remove('theme-transition')
      themeTransitionTimer = null
    }, 340)
  }
  root.dataset.theme = theme
  root.style.colorScheme = theme === 'night' ? 'dark' : 'light'
  localStorage.setItem('mw_theme', theme)
}
watch(nightMode, (v) => {
  applyTheme(v ? 'night' : 'day', themeReady)
  themeReady = true
}, { immediate: true })

function toggleTheme() {
  nightMode.value = !nightMode.value
  api.saveTheme(nightMode.value ? 'night' : 'day').catch(() => {})
}

async function loadAppSettings() {
  try {
    const s = await api.settings()
    appSettings.value = s
    if (s.pace) paceForm.value = { ...s.pace }
    // 与当前主题一致时不触发二次切换与过渡
    if ((s.theme === 'night' || s.theme === 'day') && s.theme !== document.documentElement.dataset.theme) {
      nightMode.value = s.theme === 'night'
    }
  } catch (e) { notify('加载设置失败：' + e.message) }
}

async function savePace() {
  const p = paceForm.value
  const vals = Object.values(p).map(Number)
  if (vals.some(v => !Number.isFinite(v) || v < 0)) { notify('间隔需为不小于 0 的数字', 'err'); return }
  if (p.action_delay_min > p.action_delay_max || p.song_interval_min > p.song_interval_max) {
    notify('间隔下限不能大于上限', 'err'); return
  }
  paceSaving.value = true
  try {
    const s = await api.saveSettings({ pace: p })
    appSettings.value = s
    paceForm.value = { ...s.pace }
    notify('上传节奏已保存')
  } catch (e) { notify('保存失败：' + e.message, 'err') }
  finally { paceSaving.value = false }
}

async function openLogsDir() {
  try {
    const r = await api.openLogs()
    if (!r.ok) notify('日志目录打开失败', 'err')
  } catch (e) { notify('打开失败：' + e.message, 'err') }
}

async function syncMaximized() {
  try { isMaximized.value = !!(await window.pywebview?.api?.is_maximized?.()) } catch (e) { /* 浏览器模式忽略 */ }
}
function winMinimize() { window.pywebview?.api?.minimize?.() }
async function winMaximize() {
  await window.pywebview?.api?.toggle_maximize?.()
  await syncMaximized()
}
function winClose() { window.pywebview?.api?.close?.() }

// ---- 无边框窗口自由拉伸（按下热区后由桌面端屏幕坐标同步驱动，零抖动）----
function startResize(dir, ev) {
  if (!isDesktop.value || ev.button !== 0) return
  ev.preventDefault()
  window.pywebview?.api?.begin_resize?.(dir)
}

// ---- 公共状态 ----
const health = ref(null)
const appSettings = ref(null)
const paceForm = ref({ action_delay_min: 0.5, action_delay_max: 1.2, song_interval_min: 4.0, song_interval_max: 9.0 })
const paceSaving = ref(false)
const overview = ref(null)
const dashPlatforms = [
  { id: 'fanqie', label: '番茄' },
  { id: 'qishui', label: '汽水' },
  { id: 'migu', label: '咪咕' },
  { id: 'tencent', label: '腾讯' },
]
const playbackPlatform = ref('fanqie')
const worksPlatform = ref('fanqie')
const playback = ref(null)
const worksStatus = ref(null)
const jobs = ref([])
const folders = ref([])
const platforms = ref([])
const platformInfo = ref([])
const collectorDirReady = ref(true)
const report = ref([])
const reportColumns = ref([])
const reportPlatform = ref('all')
const reportGroups = ref([])
const reportNotices = ref([])
const reportSort = ref({ group: '', column: '', desc: true })
const fieldMetaOpen = ref(false)
const fieldMetaGroup = ref('all')
const fieldMetaFocus = ref('')
const logModal = ref(null)
const toast = ref('')
const toastType = ref('info')
const pollTimer = ref(null)
const jobStatuses = new Map()   // 用于检测任务状态跃迁并给出完成反馈

// ---- 作品库状态 ----
const libraryDays = ref([])
const selectedDay = ref('')
const librarySongs = ref([])
const libraryTotal = ref(0)
const libraryOffset = ref(0)
const libraryLoading = ref(false)
const libraryHasMore = ref(false)
const lyricModal = ref('')          // 当前查看歌词的歌曲
const playingUrl = ref('')          // 当前播放的音频地址
const audioEl = ref(null)
const searchKeyword = ref('')
const searchResults = ref([])
const searchLoading = ref(false)
const searchTimer = ref(null)
const contentEl = ref(null)
const deleteSongConfirm = ref(null)   // 二次确认删除：{ kind:'library'|'creator', title, ... }
const deleteDailyConfirm = ref(null)  // 定稿库批量删除二次确认：{ ids, titles }

// ---- 作品库添加歌曲（批量上传 + 主文件名自动配对）----
const ADD_AUDIO_EXT = ['.mp3', '.wav', '.m4a', '.flac']
const ADD_COVER_EXT = ['.jpg', '.jpeg', '.png', '.webp']
const ADD_LYRIC_EXT = ['.txt', '.lrc']
const ADD_MAX_BYTES = { audio: 30 * 1024 * 1024, cover: 8 * 1024 * 1024, lyric: 200 * 1024 }
const addSongsOpen = ref(false)
const addSongsDate = ref('')
const addSongsPool = ref([])        // 原始 File[]，按主文件名分组计算预览
const addSongsTitles = ref({})      // key(小写主文件名) -> 自定义标题
const addSongsDurations = ref({})   // key -> mm:ss
const addSongsLyricChars = ref({})  // key -> 歌词字数预览
const addSongsWarnings = ref([])
const addSongsBusy = ref(false)
const addSongsDrag = ref(false)
const addSongsInput = ref(null)

function addFileKind(name) {
  const ext = ('.' + String(name || '').split('.').pop()).toLowerCase()
  if (ADD_AUDIO_EXT.includes(ext)) return 'audio'
  if (ADD_COVER_EXT.includes(ext)) return 'cover'
  if (ADD_LYRIC_EXT.includes(ext)) return 'lyric'
  return ''
}
function addFileStem(name) {
  return String(name || '').replace(/\.[^.]+$/, '').trim() || '未命名'
}
function formatFileSize(bytes) {
  const n = Number(bytes) || 0
  if (n >= 1024 * 1024) return (n / (1024 * 1024)).toFixed(1) + ' MB'
  if (n >= 1024) return Math.round(n / 1024) + ' KB'
  return n + ' B'
}
function todayStr() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
function formatSeconds(sec) {
  const s = Math.max(0, Math.floor(sec || 0))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
// 分块转 base64，避免大文件 String.fromCharCode 参数过多导致堆栈溢出
function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error(`读取 ${file.name} 失败`))
    reader.onload = () => {
      const bytes = new Uint8Array(reader.result)
      const chunk = 0x8000
      let binary = ''
      for (let i = 0; i < bytes.length; i += chunk) {
        binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk))
      }
      resolve(btoa(binary))
    }
    reader.readAsArrayBuffer(file)
  })
}
async function fileToUpload(file) {
  return { name: file.name, data: await fileToBase64(file) }
}
function readAudioDuration(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file)
    const audio = new Audio()
    let done = false
    const finish = (sec) => {
      if (done) return
      done = true
      audio.removeAttribute('src')
      audio.load()
      URL.revokeObjectURL(url)
      resolve(sec)
    }
    audio.preload = 'metadata'
    audio.onloadedmetadata = () => finish(audio.duration || 0)
    audio.onerror = () => finish(0)
    setTimeout(() => finish(0), 4000)
    audio.src = url
  })
}
const addSongsPreview = computed(() => {
  const groups = new Map()
  for (const f of addSongsPool.value) {
    const kind = addFileKind(f.name)
    if (!kind) continue
    const key = addFileStem(f.name).toLowerCase()
    if (!groups.has(key)) groups.set(key, { key, defaultTitle: addFileStem(f.name), audio: null, cover: null, lyric: null })
    const g = groups.get(key)
    if (!g[kind]) g[kind] = f
  }
  return [...groups.values()].filter(g => g.audio)
})
function onAddSongsFiles(list) {
  const incoming = Array.from(list || [])
  const warnings = []
  const accepted = []
  for (const f of incoming) {
    const kind = addFileKind(f.name)
    if (!kind) { warnings.push(`跳过不支持的文件：${f.name}`); continue }
    if (f.size > ADD_MAX_BYTES[kind]) {
      const limit = kind === 'audio' ? '30MB' : kind === 'cover' ? '8MB' : '200KB'
      warnings.push(`${f.name} 超过 ${limit} 上限，已忽略`)
      continue
    }
    accepted.push(f)
  }
  const nextPool = [...addSongsPool.value]
  for (const f of accepted) {
    if (!nextPool.some(x => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified)) {
      nextPool.push(f)
    }
  }
  const keys = new Set(nextPool.filter(f => addFileKind(f.name) === 'audio').map(f => addFileStem(f.name).toLowerCase()))
  for (const f of accepted) {
    const kind = addFileKind(f.name)
    if (kind !== 'audio' && !keys.has(addFileStem(f.name).toLowerCase())) {
      warnings.push(`未找到与 ${f.name} 同名的音频，已忽略`)
    }
  }
  const keep = new Set(addSongsPreview.value.slice(0, 20).map(g => g.key))
  if (addSongsPreview.value.length > 20) {
    addSongsPool.value = nextPool.filter(f => keep.has(addFileStem(f.name).toLowerCase()))
    warnings.push('一次最多添加 20 首，超出部分已忽略')
  } else {
    addSongsPool.value = nextPool
  }
  addSongsWarnings.value = warnings
  for (const f of accepted) {
    if (addFileKind(f.name) === 'lyric') {
      const key = addFileStem(f.name).toLowerCase()
      f.text().then(t => { addSongsLyricChars.value[key] = t.replace(/\s+/g, '').length })
        .catch(() => { addSongsLyricChars.value[key] = 0 })
    }
  }
  for (const g of addSongsPreview.value) {
    if (g.audio && !addSongsDurations.value[g.key]) {
      readAudioDuration(g.audio).then(sec => {
        if (sec > 0) addSongsDurations.value[g.key] = formatSeconds(sec)
      })
    }
  }
}
function removeAddSongsPreview(key) {
  addSongsPool.value = addSongsPool.value.filter(f => addFileStem(f.name).toLowerCase() !== key)
  delete addSongsTitles.value[key]
  delete addSongsDurations.value[key]
  delete addSongsLyricChars.value[key]
  addSongsTitles.value = { ...addSongsTitles.value }
  addSongsDurations.value = { ...addSongsDurations.value }
  addSongsLyricChars.value = { ...addSongsLyricChars.value }
  addSongsWarnings.value = []
}
function openAddSongs() {
  addSongsDate.value = selectedDay.value || todayStr()
  addSongsPool.value = []
  addSongsTitles.value = {}
  addSongsDurations.value = {}
  addSongsLyricChars.value = {}
  addSongsWarnings.value = []
  addSongsBusy.value = false
  addSongsDrag.value = false
  addSongsOpen.value = true
}
function onAddSongsDrop(e) {
  addSongsDrag.value = false
  onAddSongsFiles(e.dataTransfer?.files)
}
async function submitAddSongs() {
  const preview = addSongsPreview.value
  if (!preview.length) { notify('请先选择音频文件', 'warn'); return }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(addSongsDate.value)) { notify('请选择有效的添加日期', 'warn'); return }
  addSongsBusy.value = true
  try {
    const items = []
    for (const g of preview) {
      items.push({
        title: (addSongsTitles.value[g.key] ?? g.defaultTitle).trim(),
        duration: addSongsDurations.value[g.key] || '',
        audio: await fileToUpload(g.audio),
        cover: g.cover ? await fileToUpload(g.cover) : null,
        lyric: g.lyric ? await fileToUpload(g.lyric) : null,
      })
    }
    const res = await api.addLibrarySongs({ date: addSongsDate.value, items })
    addSongsOpen.value = false
    addSongsPool.value = []
    addSongsTitles.value = {}
    addSongsDurations.value = {}
    addSongsLyricChars.value = {}
    addSongsWarnings.value = []
    await loadLibraryDays()
    await selectDay(addSongsDate.value)
    notify(`已添加 ${res.added?.length || items.length} 首歌曲`)
  } catch (e) { notify('添加失败：' + e.message, 'err') }
  finally { addSongsBusy.value = false }
}

function askDeleteLibrarySong(s) {
  deleteSongConfirm.value = {
    kind: 'library', title: s.title, date: s.date || selectedDay.value, seq: s.seq,
    subtitle: `${s.created_at || s.date} · 作品库`,
  }
}
function askDeleteCreatorSong(tr) {
  deleteSongConfirm.value = {
    kind: 'creator', title: tr.title, batchId: tr.batchId, index: tr.index,
    subtitle: `${tr.batchDate} · 创作成品库（同步删除作品库对应曲目）`,
  }
}
async function confirmDeleteSong() {
  const d = deleteSongConfirm.value
  if (!d) return
  try {
    const r = d.kind === 'library'
      ? await api.deleteLibrarySong(d.date, d.seq, d.title)
      : await api.deleteCreatorLibrarySong(d.batchId, d.index)
    deleteSongConfirm.value = null
    stopPlay()
    await Promise.all([loadLibraryDays(), loadLibrary(true), loadCreatorBatches(true)])
    notify(`已删除《${d.title}》${d.kind === 'creator' && r.library_deleted?.length ? '，作品库已同步' : ''}`)
  } catch (e) { notify('删除失败：' + e.message, 'err') }
}

function askDeleteDailyTracks() {
  const ids = selectedDailyIds.value.slice()
  if (!ids.length) return
  const titles = creatorDailyTracks.value
    .filter(t => ids.includes(t.id))
    .map(t => `${t.id}《${t.title}》`)
  deleteDailyConfirm.value = { ids, titles }
}
async function confirmDeleteDailyTracks() {
  const d = deleteDailyConfirm.value
  if (!d) return
  try {
    const r = await api.deleteDailyTracks(d.ids)
    deleteDailyConfirm.value = null
    const removed = new Set(d.ids)
    selectedDailyIds.value = selectedDailyIds.value.filter(id => !removed.has(id))
    skipDailyCountWatch = true
    creatorForm.value.count = selectedDailyIds.value.length
    nextTick(() => { skipDailyCountWatch = false })
    await Promise.all([loadDailyTracks(), loadCreatorDailyTracks(), loadCreatorOptions()])
    notify(`已从定稿库删除 ${r.deleted} 首，剩余 ${r.remaining} 首（写回前已自动备份）`)
  } catch (e) { notify('删除定稿失败：' + e.message, 'err') }
}

// ---- 平台账号（仅登录过才有）----
const accountPlatforms = ref([])
const accounts = ref([])
const accountStates = ref({})
const accountHistory = ref([])
const accountModal = ref(false)
const accountForm = ref({ platform: 'fanqie', user: '' })
const collectUser = ref('')
const collectPlatform = ref('all')

async function loadAccounts() {
  accountsLoading.value = true
  try {
    const r = await api.accounts()
    accountPlatforms.value = r.platforms || []
    accounts.value = r.accounts || []
    accountHistory.value = r.history || []
    accountStates.value = r.platform_states || {}
  } catch (e) { notify('加载平台账号失败：' + e.message) }
  finally { accountsLoading.value = false }
}
function accountNames(pid) {
  return accounts.value.filter(a => a.platform === pid).map(a => a.name)
}
function historyNames(pid) {
  return accountHistory.value.filter(h => h.platform === pid).map(h => h.name)
}
function openAccountModal() {
  accountForm.value.platform = 'fanqie'
  accountForm.value.user = historyNames('fanqie')[0] || ''
  accountModal.value = true
}
watch(() => accountForm.value.platform, (pid) => {
  accountForm.value.user = historyNames(pid)[0] || ''
})
async function loginAccount() {
  const pid = accountForm.value.platform
  const label = accountPlatforms.value.find(p => p.id === pid)?.label || pid
  const user = accountForm.value.user
  accountModal.value = false
  await startJob(api.loginAccount({ platform: pid, user }), `${label}登录`)
}
async function removeHistory(platform, name) {
  try {
    await api.deleteAccountHistory(platform, name)
    await loadAccounts()
    const label = accountPlatforms.value.find(p => p.id === platform)?.label || platform
    notify(`已删除 ${label} · ${name}`)
  } catch (e) { notify('删除失败：' + e.message, 'err') }
}
async function detectAccounts() {
  try {
    const r = await api.detectAccounts()
    await loadAccounts()
    notify(r.ok ? '已刷新各平台登录态' : '未识别到已登录平台，请点击登录')
  } catch (e) { notify('识别失败：' + e.message, 'err') }
}
async function startCollect() {
  const pid = collectPlatform.value
  const info = platformInfo.value.find(p => p.id === pid)
  if (info?.capabilities && info.capabilities.supports_fetch === false) {
    notify(info.reason || `${info.label}采集器尚未接入`, 'warn')
    return
  }
  if (!info && pid !== 'all') {
    notify('该平台采集器尚未接入', 'warn')
    return
  }
  await startJob(api.collectorFetch(pid, collectUser.value), '采集任务')
}

// ---- 表单状态 ----
const fetchPlatform = ref('all')
const selectedFolder = ref('')
const uploadPlatform = ref('fanqie')
const uploadMode = ref('fill')
const testCount = ref(1)
const confirmNext = ref(false)
const uploaderPlatforms = ref([])
const tencentConfig = ref(null)
const tencentSettingsOpen = ref(false)
const tencentSettingsSaving = ref(false)
const tencentForm = ref({
  album_name: '', album_type: 'EP/Single', album_genre: '流行', album_language: 'auto',
  song_language: 'auto', song_genre: '流行', song_version: '完整版',
  ai_music: true, ai_tool: '汽水妙响', delete_sensitive: true, test_count: 0,
})
// ---- 定稿：查看、修改与自定义设置 ----
const dailyTracks = ref([])
const dailyLoading = ref(false)
const dailyEdit = ref(null)
const dailySaving = ref(false)
const dailySettings = ref({ 每日数量: 0, 随机戏腔: false, 站点: '', 音色增强: '' })
const dailyCustomOpen = ref(false)
const dailySettingsSaving = ref(false)
// 定稿页三平台分类与筛选（各平台独立从 01 编号、独立批量生产）
const dailyPlatformFilter = ref('all')
const dailyPlatformMeta = ref([
  { id: 'qishui', label: '汽水音乐' },
  { id: 'fanqie', label: '番茄音乐' },
  { id: 'tencent', label: '腾讯系' },
])
const dailyClassifying = ref(false)

const dailyPlatformOptions = computed(() => [
  { value: 'all', label: '全部平台' },
  ...dailyPlatformMeta.value.map(p => ({ value: p.id, label: p.label })),
])
const dailyVisibleTracks = computed(() => {
  const f = dailyPlatformFilter.value
  return f && f !== 'all' ? dailyTracks.value.filter(t => t.平台 === f) : dailyTracks.value
})
// 每日数量自动识别当前平台实际曲目数（不固定上限，删除或补歌后立即跟随）
const dailyPlatformCount = computed(() => dailyVisibleTracks.value.length)
watch(dailyPlatformFilter, () => {
  dailySettings.value.每日数量 = dailyPlatformCount.value
})
const dailyEditPlatformOptions = computed(() => [
  { value: '', label: '按规则自动分类' },
  ...dailyPlatformMeta.value.map(p => ({ value: p.id, label: p.label })),
])
function dailySeq(track) {
  const i = dailyVisibleTracks.value.findIndex(t => t.id === track.id)
  return i >= 0 ? i + 1 : (dailyTracks.value.findIndex(t => t.id === track.id) + 1 || 1)
}
function dailyPlatformShort(pid) {
  return { qishui: '汽水', fanqie: '番茄', tencent: '腾讯' }[pid] || '未分类'
}
function dailyPlatformClass(pid) {
  return ['qishui', 'fanqie', 'tencent'].includes(pid) ? pid : 'none'
}

async function loadDailyTracks() {
  dailyLoading.value = true
  try {
    const res = await api.dailyTracks()
    dailyTracks.value = res.tracks || []
    dailySettings.value = {
      每日数量: res.每日数量 ?? dailyTracks.value.length,
      随机戏腔: !!res.随机戏腔,
      站点: res.站点 || '',
      音色增强: res.音色增强 || '',
    }
    if (Array.isArray(res.平台选项) && res.平台选项.length) {
      dailyPlatformMeta.value = res.平台选项.map(p => ({ id: p.value, label: p.label }))
    }
    dailySettings.value.每日数量 = dailyPlatformCount.value
  } catch (e) { notify('加载定稿失败：' + e.message) }
  finally { dailyLoading.value = false }
}

async function classifyDailyTracksNow() {
  if (dailyClassifying.value) return
  dailyClassifying.value = true
  try {
    const res = await api.classifyDailyTracks(false)
    await loadDailyTracks()
    const c = res.counts || {}
    notify(`按规则分类完成：更新 ${res.updated ?? 0} 首 · 汽水 ${c.qishui ?? 0} / 番茄 ${c.fanqie ?? 0} / 腾讯 ${c.tencent ?? 0}`)
  } catch (e) { notify('按规则分类失败：' + e.message, 'err') }
  finally { dailyClassifying.value = false }
}

async function saveDailySettings(patch = {}) {
  const scope = dailyPlatformFilter.value
  const min = scope === 'all' ? 1 : 0
  const isCount = Object.prototype.hasOwnProperty.call(patch, '每日数量')
  const payload = {
    ...dailySettings.value,
    ...patch,
    平台: scope,
    每日数量: isCount ? Number(patch.每日数量) : (scope === 'all' ? dailyTracks.value.length : dailyPlatformCount.value),
  }
  if (!Number.isInteger(payload.每日数量) || payload.每日数量 < min || payload.每日数量 > 100) {
    notify(`定稿数量需在 ${min}-100 之间`, 'warn')
    return
  }
  dailySettingsSaving.value = true
  try {
    const res = await api.saveDailySettings(payload)
    await loadDailyTracks()
    // 与创作台定稿曲库 / 总览出歌数量联动
    loadCreatorDailyTracks()
    loadCreatorOptions()
    notify(isCount
      ? `已调整${scope === 'all' ? '全部平台' : dailyPlatformShort(scope)}数量：${res.平台数量 ?? res.每日数量} 首`
      : `定稿设置已保存：每日 ${res.每日数量} 首`)
  } catch (e) { notify('保存定稿设置失败：' + e.message, 'err') }
  finally { dailySettingsSaving.value = false }
}
function stepDailyCount(delta) {
  if (dailySettingsSaving.value) return
  const scope = dailyPlatformFilter.value
  const min = scope === 'all' ? 1 : 0
  const current = Number(dailySettings.value.每日数量) || min
  const next = Math.min(100, Math.max(min, current + delta))
  if (next === current) return
  if (next > current && dailyTracks.value.length + (next - current) > 100) {
    notify('每日定稿总数量上限为 100 首', 'warn')
    return
  }
  dailySettings.value.每日数量 = next
  saveDailySettings({ 每日数量: next })
}

function openDailyEdit(track) {
  dailyEdit.value = {
    ...track,
    平台: track.平台 || '',
    header: track.header || '',
    sections: (track.sections || []).map(s => ({ ...s })),
  }
}

async function openDailyEditById(id) {
  if (!dailyTracks.value.length) await loadDailyTracks()
  const t = dailyTracks.value.find(x => x.id === id)
  if (t) openDailyEdit(t)
  else notify('未找到该定稿曲目', 'warn')
}

async function saveDailyEdit() {
  if (!dailyEdit.value) return
  const edit = dailyEdit.value
  const prompt = (edit.header || '') + (edit.sections || []).map(s => s.label + (s.body || '')).join('')
  const payload = {
    标题: edit.标题,
    提示词: prompt,
    类型: edit.类型,
    音色: edit.音色,
    纯音乐: edit.纯音乐,
  }
  if (edit.平台) payload.平台 = edit.平台
  dailySaving.value = true
  try {
    const res = await api.saveDailyTrack(edit.id, payload)
    const idx = dailyTracks.value.findIndex(x => x.id === res.track.id)
    if (idx >= 0) dailyTracks.value[idx] = res.track
    notify(`已保存 ${res.track.id}《${res.track.标题}》`)
    dailyEdit.value = null
    // 与创作台「定稿曲库」、总览「出歌」保持同一数据源，保存后即时同步
    await loadDailyTracks()
    loadCreatorDailyTracks()
    loadCreatorOptions()
  } catch (e) { notify('保存失败：' + e.message, 'err') }
  finally { dailySaving.value = false }
}

// ---- 批量上传：歌名列表 + 实时进度 ----
const uploadSongs = ref([])
const uploadSongsLoading = ref(false)
const uploadJobId = ref('')
const uploadPanelOpen = ref(false)     // 双卡默认收起，启动/列出后自动展开
const uploadPaused = ref(false)
const backgroundUploadActive = ref(false)  // 上传启动后浏览器放后台，工作台保持可见，全部完成后弹出浏览器
const progressPanelEl = ref(null)
const uploadProgress = ref({ status: 'idle', currentSeq: 0, currentTitle: '', done: 0, total: 0, events: [], fillDone: false, message: '' })
const uploaderSession = ref(null)

const uploadRunning = computed(() => uploadProgress.value.status === 'running' || uploadProgress.value.status === 'queued')
const uploadFillDone = computed(() => !!uploadProgress.value.fillDone)
const canReconnectUpload = computed(() => !!uploaderSession.value?.can_reconnect && !uploadRunning.value)

// 切换导出批次时清空旧歌名与旧进度，避免传错日期后残留上一次的交互状态
watch(selectedFolder, (folder, old) => {
  if (!old || folder === old) return
  uploadSongs.value = []
  uploadJobId.value = ''
  uploadPaused.value = false
  uploadProgress.value = { status: 'idle', currentSeq: 0, currentTitle: '', done: 0, total: 0, events: [], fillDone: false, message: '' }
  api.uploaderPause(false).catch(() => {})
})

// 逐首上传状态：优先用任务日志事件，配合已列出的歌名顺序
const uploadTrack = computed(() => {
  const ev = uploadProgress.value.events || []
  const bySeq = new Map(ev.map(e => [e.seq, e]))
  const base = uploadSongs.value.length
    ? uploadSongs.value.map(s => ({ seq: s.seq, title: s.title }))
    : ev.map(e => ({ seq: e.seq, title: e.title }))
  return base.map(s => {
    const e = bySeq.get(s.seq)
    if (e) return { seq: s.seq, title: s.title, state: e.state }
    let state = 'wait'
    if (uploadProgress.value.done >= s.seq) state = 'done'
    else if (uploadProgress.value.status === 'running' && uploadProgress.value.currentSeq === s.seq) state = 'doing'
    return { seq: s.seq, title: s.title, state }
  })
})

const currentTitle = computed(() =>
  navGroups.flatMap(g => g.items).find(n => n.id === currentView.value)?.label || ''
)
const runningJobs = computed(() => jobs.value.filter(j => j.status === 'running' || j.status === 'queued'))

function notify(msg, type = 'info', duration = 3200) {
  toast.value = msg
  toastType.value = type
  setTimeout(() => { if (toast.value === msg) toast.value = '' }, duration)
}

const JOB_LABELS = {
  'collector/fetch': '数据采集任务',
  'collector/login': '平台登录任务',
  'uploader/upload': '批量上传任务',
  'uploader/login': '上传登录任务',
  'pipeline/prepare': '素材准备任务',
  'pipeline/archive': '歌曲归档任务',
  'pipeline/verify': '定稿校验任务',
  'pipeline/stats': '数据统计任务',
  'pipeline/ngram': '歌词查重任务',
  'pipeline/bridge': '数据桥接任务',
  'pipeline/daily': '每日定稿任务',
}
const JOB_STATUS_LABELS = {
  queued: '排队中',
  running: '运行中',
  succeeded: '成功',
  failed: '失败',
  cancelled: '已取消',
  canceled: '已取消',
  paused: '已暂停',
}
const JOB_MODULE_LABELS = {
  collector: '数据采集',
  uploader: '批量上传',
  pipeline: '出歌流水线',
}
function workStatusClass(label) {
  return { '已上架': 'ok', '未通过': 'err', '已下架': 'off', '审核中': 'warn', '不可用': 'off' }[label] || 'off'
}
function jobLabel(job) {
  const key = `${job.module}/${job.action}`
  if (JOB_LABELS[key]) return JOB_LABELS[key]
  const mod = JOB_MODULE_LABELS[job.module] || '后台'
  const act = String(job.action || '').replace(/[_-]/g, ' ')
  return act ? `${mod} · ${act}任务` : `${mod}任务`
}
function jobStatusLabel(status) {
  return JOB_STATUS_LABELS[status] || status
}
function notifyJobFinished(job) {
  const label = jobLabel(job)
  if (job.status === 'succeeded') notify(`${label}已完成`, 'ok', 5000)
  else if (job.status === 'failed') notify(`${label}失败：${(job.error || '').slice(0, 60)}`, 'err', 5500)
  else notify(`${label}已取消`, 'warn', 4200)
}
function trackJobTransitions() {
  const seen = new Set()
  for (const job of jobs.value) {
    seen.add(job.id)
    const prev = jobStatuses.get(job.id)
    if (prev && prev !== job.status && ['succeeded', 'failed', 'cancelled'].includes(job.status)) {
      // 后台上传已有专门的弹出与完成提示，避免重复
      const handledByBackground = job.module === 'uploader' && job.action === 'upload' && backgroundUploadActive.value
      if (!handledByBackground) notifyJobFinished(job)
      if (job.module === 'collector' && job.action === 'login') {
        loadAccounts()
        if (currentView.value === 'creator') loadCreatorStatus(true)
      }
    }
    jobStatuses.set(job.id, job.status)
  }
  for (const id of [...jobStatuses.keys()]) if (!seen.has(id)) jobStatuses.delete(id)
}

async function refresh() {
  try {
    const [h, o, pb, ws, j, f, p, r, ps, up] = await Promise.all([
      api.health(), api.overview(), api.playback(playbackPlatform.value), api.worksStatus(worksPlatform.value), api.jobs(),
      api.uploaderFolders(), api.platformList(), api.collectorReport(reportPlatform.value),
      api.uploaderPauseState(), api.uploaderPlatforms(),
    ])
    health.value = h
    overview.value = o
    playback.value = pb
    worksStatus.value = ws
    jobs.value = j.jobs || []
    folders.value = f.folders || []
    platforms.value = p.platforms || []
    platformInfo.value = p.platform_info || []
    collectorDirReady.value = p.data_dir_exists !== false
    report.value = r.rows || []
    reportColumns.value = r.columns || []
    reportGroups.value = r.groups || []
    reportNotices.value = r.notices || []
    uploaderPlatforms.value = up.platforms || []
    tencentConfig.value = up.tencent_config || null
    if (up.tencent_config && !tencentSettingsOpen.value) applyTencentConfig(up.tencent_config)
    uploadPaused.value = !!ps.paused
    if (!selectedFolder.value && folders.value.length) selectedFolder.value = folders.value[0].path
    trackJobTransitions()
    syncUploadProgress()
    loadCreatorBatches(true)
    if (currentView.value === 'creator') {
      loadCreatorStatus(false)
      const now = Date.now()
      if (now - lastModelQuotaPoll > 15000) {
        lastModelQuotaPoll = now
        refreshCreatorModels(false)
      }
    }
    if (currentView.value === 'uploader') loadUploaderSession()
    // 上传启动后浏览器处于后台：全部填完或任务终结后弹出浏览器供核对
    if (backgroundUploadActive.value) {
      const my = jobs.value.find(j => j.id === uploadJobId.value)
      const anyRunning = jobs.value.some(j => j.status === 'running' || j.status === 'queued')
      const fillDone = (my?.logs || []).some(l => l.includes('=== 上传填写全部完成 ==='))
      if (fillDone || (!anyRunning && (!my || !['running', 'queued'].includes(my.status)))) {
        backgroundUploadActive.value = false
        api.uploaderForeground().catch(() => {})
        notify(fillDone ? '上传任务已完成，浏览器已弹出请核对' : (my?.status === 'succeeded' ? '上传任务已完成' : '上传已结束，请查看结果'), my?.status === 'failed' ? 'err' : 'ok', 5000)
      }
    }
  } catch (e) {
    notify('连接后端失败：' + e.message)
  }
}

// 三态空值："" / null -> 「—」（未采集）；真实 0 -> 「0」；非数字原样展示
function formatMetricCell(value) {
  if (value === null || value === undefined) return '—'
  const text = String(value).trim()
  if (!text) return '—'
  const num = Number(text.replace(/,/g, ''))
  return Number.isFinite(num) ? String(num) : text
}
function groupDisplayRows(group) {
  const recent = (group.rows || []).slice().reverse().slice(0, 12)
  const sort = reportSort.value
  if (sort.group !== group.platform || !sort.column) return recent
  const col = sort.column
  const numOf = (v) => {
    if (v === null || v === undefined || String(v).trim() === '') return null
    const n = Number(String(v).replace(/,/g, ''))
    return Number.isFinite(n) ? n : null
  }
  return recent.slice().sort((a, b) => {
    const x = numOf(a[col]); const y = numOf(b[col])
    let cmp = 0
    if (x !== null && y !== null) cmp = x - y
    else cmp = String(a[col] ?? '').localeCompare(String(b[col] ?? ''), 'zh-CN')
    return sort.desc ? -cmp : cmp
  })
}
function toggleReportSort(pid, column) {
  const cur = reportSort.value
  reportSort.value = (cur.group === pid && cur.column === column)
    ? { group: pid, column, desc: !cur.desc }
    : { group: pid, column, desc: true }
}
function openFieldMeta(pid = 'all', column = '') {
  fieldMetaGroup.value = pid
  fieldMetaFocus.value = column
  fieldMetaOpen.value = true
}
function fieldMetaGroups() {
  const byId = Object.fromEntries(reportGroups.value.map(g => [g.platform, g]))
  if (fieldMetaGroup.value === 'all') return reportGroups.value
  return byId[fieldMetaGroup.value] ? [byId[fieldMetaGroup.value]] : reportGroups.value
}
async function loadCollectorReport() {
  try {
    const r = await api.collectorReport(reportPlatform.value)
    report.value = r.rows || []
    reportColumns.value = r.columns || []
    reportGroups.value = r.groups || []
    reportNotices.value = r.notices || []
    const p = await api.platformList()
    platformInfo.value = p.platform_info || []
  } catch (e) { notify('加载采集报表失败：' + e.message, 'err') }
}
watch(reportPlatform, () => { loadCollectorReport() })

async function switchPlaybackPlatform(pid) {
  playbackPlatform.value = pid
  playbackLoading.value = true
  try { playback.value = await api.playback(pid) }
  catch (e) { notify('加载播放数据失败：' + e.message, 'err') }
  finally { playbackLoading.value = false }
}
async function switchWorksPlatform(pid) {
  worksPlatform.value = pid
  worksLoading.value = true
  try { worksStatus.value = await api.worksStatus(pid) }
  catch (e) { notify('加载作品状态失败：' + e.message, 'err') }
  finally { worksLoading.value = false }
}
function platformLabel(pid) {
  return dashPlatforms.find(p => p.id === pid)?.label || pid
}

function syncUploadProgress() {
  if (!uploadJobId.value) return
  const job = jobs.value.find(j => j.id === uploadJobId.value)
  if (!job) return
  const lines = job.logs || []
  let currentSeq = 0
  let currentTitle = ''
  let done = 0
  let total = uploadProgress.value.total
  const events = []
  for (const line of lines) {
    let m = line.match(/=== 歌曲 (\d+)：(.+?) ===/)
    if (m) {
      const seq = Number(m[1])
      currentSeq = seq
      currentTitle = m[2]
      events.push({ seq, title: m[2], state: 'doing' })
      // 保底：若预读歌名失败，从日志按序补齐到「歌曲顺序」
      if (!uploadSongs.value.some(s => s.seq === seq)) {
        uploadSongs.value = [...uploadSongs.value, { seq, title: m[2] }].sort((a, b) => a.seq - b.seq)
      }
    }
    m = line.match(/=== 歌曲 (\d+) 填写完成/)
    if (m) {
      const seq = Number(m[1])
      done = Math.max(done, seq)
      const ev = events.find(e => e.seq === seq)
      if (ev) ev.state = 'done'
      else events.push({ seq, title: uploadSongs.value.find(s => s.seq === seq)?.title || '', state: 'done' })
    }
    m = line.match(/=== 歌曲 (\d+) 已删除（敏感词）：(.+?) ===/)
    if (m) {
      const seq = Number(m[1])
      const ev = events.find(e => e.seq === seq)
      if (ev) { ev.state = 'deleted'; ev.reason = m[2] }
      else events.push({ seq, title: uploadSongs.value.find(s => s.seq === seq)?.title || '', state: 'deleted', reason: m[2] })
      done = Math.max(done, seq)
    }
    m = line.match(/✗ 歌曲 (\d+)《(.+?)》失败/)
    if (m) {
      const seq = Number(m[1])
      const ev = events.find(e => e.seq === seq)
      if (ev) ev.state = 'failed'
      else events.push({ seq, title: m[2], state: 'failed' })
    }
    m = line.match(/本次填写：第 \d+ ~ \d+ 首，共 (\d+) 首/)
    if (m) { total = Number(m[1]) }
  }
  const status = job.status
  const fillDone = lines.some(l => l.includes('=== 上传填写全部完成 ==='))
  const notLoggedIn = lines.some(l => l.includes('=== 腾讯上传未登录，请在【设置】页登录腾讯后重试 ==='))
  const activeSeq = currentSeq > done ? currentSeq : 0
  uploadProgress.value = {
    status,
    currentSeq: activeSeq,
    currentTitle: activeSeq ? currentTitle : '',
    done,
    total,
    events,
    fillDone,
    message: status === 'paused' ? '' : (notLoggedIn ? '腾讯上传未登录，请在【设置】页登录腾讯后重试' : (job.error || '')),
  }
  if (fillDone && backgroundUploadActive.value) {
    backgroundUploadActive.value = false
    api.uploaderForeground().catch(() => {})
    notify('上传任务已完成，浏览器已弹出请核对后关闭', 'ok', 5000)
  }
}

function applyTencentConfig(cfg) {
  if (!cfg) return
  tencentForm.value = {
    album_name: cfg.album?.name || '',
    album_type: cfg.album?.type || 'EP/Single',
    album_genre: cfg.album?.genre || '流行',
    album_language: cfg.album?.language || 'auto',
    song_language: cfg.song?.language || 'auto',
    song_genre: cfg.song?.genre || '流行',
    song_version: cfg.song?.version || '完整版',
    ai_music: ['是', 'true', true, 1].includes(cfg.song?.ai_music),
    ai_tool: cfg.song?.ai_tool || '汽水妙响',
    delete_sensitive: cfg.delete_sensitive !== false,
    test_count: Number(cfg.test_count || 0),
  }
}
const uploaderCaps = computed(() =>
  uploaderPlatforms.value.find(p => p.id === uploadPlatform.value)?.capabilities || {}
)
const uploaderSupported = computed(() => !!uploaderCaps.value.supports_background || uploadPlatform.value === 'fanqie')
function openTencentSettings() {
  applyTencentConfig(tencentConfig.value)
  tencentSettingsOpen.value = !tencentSettingsOpen.value
}
async function saveTencentSettings() {
  tencentSettingsSaving.value = true
  try {
    tencentConfig.value = await api.saveTencentUploadConfig(tencentForm.value)
    applyTencentConfig(tencentConfig.value)
    notify('腾讯上传设置已保存')
  } catch (e) { notify('保存腾讯上传设置失败：' + e.message, 'err') }
  finally { tencentSettingsSaving.value = false }
}
watch(uploadPlatform, (pid) => {
  uploadSongs.value = []
  uploadProgress.value = { status: 'idle', currentSeq: 0, currentTitle: '', done: 0, total: 0, events: [], fillDone: false, message: '' }
  uploadPanelOpen.value = false
  uploadJobId.value = ''
  uploadPaused.value = false
  confirmNext.value = false
  backgroundUploadActive.value = false
  if (pid === 'tencent') tencentSettingsOpen.value = false
})

async function listUploadSongs() {
  uploadSongsLoading.value = true
  try {
    const res = await api.uploaderList({
      platform: uploadPlatform.value,
      folder: selectedFolder.value,
    })
    uploadSongs.value = res.songs || []
    uploadPanelOpen.value = true
    notify(`已列出 ${res.total || 0} 首歌曲`)
    await nextTick()
    progressPanelEl.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  } catch (e) { notify('列出歌曲失败：' + e.message) }
  finally { uploadSongsLoading.value = false }
}

// ---- 总览快速操作：抓数据 / 上传 一键直启 ----
const quickFetching = computed(() => jobs.value.some(
  j => j.module === 'collector' && j.action === 'fetch' && (j.status === 'running' || j.status === 'queued')
))
async function quickFetch() {
  if (quickFetching.value) return
  await startJob(api.collectorFetch(fetchPlatform.value, collectUser.value), '采集任务')
}
async function quickUpload() {
  if (uploadRunning.value) { notify('已有上传任务在运行'); return }
  // 使用当前上传平台选择（默认番茄），不强制改回番茄
  await onViewChange('uploader')
  await startUpload()
}

// ---- 总览「出歌」：按每日定稿默认数量一键自动制作（定稿多少首生成多少首） ----
const quickProducer = computed(() => creatorBatches.value.find(b =>
  ['queued', 'running', 'paused', 'preview'].includes(b.status) && b.config?.lyric_source === 'daily') || null)
const quickSongCount = computed(() => Number(dailySettings.value.每日数量) || dailyTracks.value.length || creatorOptions.value?.daily_total || 0)
async function startQuickProduce() {
  if (quickProducer.value) {
    creatorSelectedId.value = quickProducer.value.id
    await onViewChange('creator')
    notify(`已定位到进行中的定稿制作：${quickProducer.value.stats?.exported ?? 0}/${quickProducer.value.stats?.total ?? 0} 首`)
    return
  }
  // 选中平台时按该平台定稿独立批量生产（从其第 1 首开始）；全部平台保持原全量口径
  const platformOnly = dailyPlatformFilter.value !== 'all'
  const dailyIds = platformOnly ? dailyVisibleTracks.value.map(t => t.id) : []
  const produceCount = platformOnly ? dailyIds.length : quickSongCount.value
  if (!produceCount) { notify('当前平台暂无可制作的定稿曲目', 'warn'); return }
  try {
    const models = creatorModelOptions.value
    const model = models.includes(creatorOptions.value?.defaults?.model) ? creatorOptions.value.defaults.model : (models[0] || 'Sway v5.5')
    const r = await api.createCreatorBatch({
      count: produceCount,
      lyric_source: 'daily',
      daily_ids: dailyIds,
      theme: 'all',
      mode: 'formal',
      voice: '不限',
      model,
      dedup: 'standard',
      preview_first: false,
    })
    creatorSelectedId.value = r.batch.id
    await loadCreatorBatches(true)
    await onViewChange('creator')
    notify(`已按每日定稿启动自动制作：${produceCount} 首${platformOnly ? `（${dailyPlatformShort(dailyPlatformFilter.value)}）` : ''}`)
  } catch (e) { notify('启动定稿制作失败：' + e.message, 'err') }
}

async function loadUploaderSession() {
  try { uploaderSession.value = await api.uploaderSession() }
  catch (e) { /* 会话探测失败不打扰，下一轮重试 */ }
}
async function reconnectUpload() {
  try {
    const res = await api.uploaderReconnect()
    const sess = res.session || {}
    uploadJobId.value = res.job?.id || uploadJobId.value
    uploadPaused.value = false
    uploadProgress.value = {
      status: res.job?.status === 'succeeded' ? 'succeeded' : 'running',
      currentSeq: 0, currentTitle: '',
      done: sess.done || 0,
      total: sess.total || (sess.songs || []).length,
      events: (sess.songs || []).map((s, i) => ({ seq: i + 1, title: s.title, state: s.ok ? 'done' : 'failed' })),
      fillDone: res.job?.status === 'succeeded',
      message: sess.message || '',
    }
    if (!uploadSongs.value.length && (sess.songs || []).length) {
      uploadSongs.value = sess.songs.map((s, i) => ({ seq: i + 1, title: s.title }))
    }
    uploadPanelOpen.value = true
    notify(`已重新连接上传任务，进度已同步（${sess.done || 0}/${sess.total || 0} 首）；浏览器保持打开，不会重复上传`, 'ok', 6000)
    await loadUploaderSession()
    await refresh()
  } catch (e) { notify('重新连接失败：' + e.message, 'err', 5000) }
}

async function startUpload() {
  if (uploaderSession.value?.can_reconnect) {
    notify('已有上传任务仍在运行，请先重新连接（不要关闭浏览器）', 'warn', 5000)
    return
  }
  const pid = uploadPlatform.value
  if (pid !== 'fanqie' && pid !== 'tencent') {
    notify(`${platformLabel(pid)}上传尚未接入`, 'warn')
    return
  }
  const canNext = uploaderCaps.value.supports_next_step !== false
  if (!canNext) confirmNext.value = false
  try {
    await api.uploaderPause(false)
    // 先同步拉齐当前目录歌曲顺序再启动：避免窗口最小化后异步请求被节流导致「歌曲顺序」空白
    try {
      const list = await api.uploaderList({ platform: pid, folder: selectedFolder.value })
      uploadSongs.value = list.songs || []
    } catch (e) {
      notify('预读歌名失败，上传时将从日志逐首补齐')
    }
    const startSeq = Number(uploadStartSeq.value) || 1
    const payload = {
      platform: pid,
      folder: selectedFolder.value,
      start: startSeq > 1 ? startSeq : undefined,
      test: uploadMode.value === 'test' ? testCount.value : undefined,
      next_step: canNext ? confirmNext.value : false,
      confirm: canNext ? confirmNext.value : false,
    }
    if (pid === 'tencent' && uploadMode.value !== 'test' && Number(tencentForm.value.test_count) > 0) {
      payload.test = Number(tencentForm.value.test_count)
    }
    const res = await api.uploaderUpload(payload)
    uploadJobId.value = res.job_id
    uploadPaused.value = false
    uploadProgress.value = { status: 'running', currentSeq: 0, currentTitle: '', done: 0, total: 0, events: [], fillDone: false, message: '' }
    uploadPanelOpen.value = true
    backgroundUploadActive.value = true
    notify('上传任务已启动，浏览器已放后台，完成后会自动弹出')
    await nextTick()
    progressPanelEl.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    setTimeout(refresh, 300)
  } catch (e) { notify('启动失败：' + e.message) }
}

async function pauseUpload() {
  if (!uploadJobId.value) return
  try {
    await api.uploaderPause(true)
    uploadPaused.value = true
    notify('已挂起，当前这首填完后停在下一首前')
    refresh()
  } catch (e) { notify('挂起失败：' + e.message) }
}

async function resumeUpload() {
  try {
    await api.uploaderPause(false)
    uploadPaused.value = false
    // 仅在仍有上传任务时把浏览器放回后台，避免解除残留旗标时误最小化窗口
    if (uploadRunning.value) {
      backgroundUploadActive.value = true
      api.uploaderBackground().catch(() => {})
      notify('已继续上传，浏览器保持后台')
    } else {
      notify('已解除挂起状态')
    }
    refresh()
  } catch (e) { notify('继续失败：' + e.message) }
}

async function stopUpload() {
  if (!uploadJobId.value) return
  try {
    await api.uploaderPause(false)
    uploadPaused.value = false
    await api.cancelJob(uploadJobId.value)
    notify('已停止上传任务')
    refresh()
  } catch (e) { notify('停止失败：' + e.message) }
}

function showUploadBrowser() {
  api.uploaderForeground().catch(() => {})
}

async function closeUploadBrowser() {
  try {
    const r = await api.uploaderClose()
    uploadJobId.value = ''
    uploadProgress.value.fillDone = false
    notify(`已关闭 ${r.closed ?? 0} 个上传浏览器进程`)
  } catch (e) { notify('关闭失败：' + e.message) }
}

async function startJob(promise, label) {
  try {
    const res = await promise
    notify(`${label}已启动（任务 ${res.job_id.slice(0, 8)}）`)
    setTimeout(refresh, 300)
  } catch (e) { notify('启动失败：' + e.message) }
}

async function cancelJob(id) {
  try { await api.cancelJob(id); notify('已请求取消'); refresh() }
  catch (e) { notify('取消失败：' + e.message) }
}

async function viewJobLogs(id) {
  logLoading.value = true
  logModal.value = null
  try {
    const res = await api.jobLog(id)
    const job = jobs.value.find(j => j.id === id)
    logModal.value = {
      title: jobLabel({ module: res.module || job?.module || '', action: res.action || job?.action || '' }),
      status: jobStatusLabel(res.status || job?.status || ''),
      createdAt: job?.created_at || '',
      lines: res.lines || [],
      error: res.error || '',
    }
  } catch (e) { notify('读取日志失败：' + e.message, 'err') }
  finally { logLoading.value = false }
}

// ---- 作品库 ----
async function loadLibraryDays() {
  try {
    const res = await api.libraryDays()
    libraryDays.value = res.days || []
    if (!selectedDay.value && libraryDays.value.length) {
      selectedDay.value = libraryDays.value[0].date
    }
  } catch (e) { notify('加载作品库日期失败：' + e.message) }
}

async function loadLibrary(reset = true) {
  if (!selectedDay.value) return
  libraryLoading.value = true
  try {
    if (reset) { libraryOffset.value = 0; librarySongs.value = []; lyricModal.value = '' }
    const res = await api.librarySongs(selectedDay.value, libraryOffset.value, 8)
    librarySongs.value = reset ? (res.songs || []) : [...librarySongs.value, ...(res.songs || [])]
    libraryTotal.value = res.total || 0
    libraryOffset.value = libraryOffset.value + (res.songs || []).length
    libraryHasMore.value = !!res.has_more
    syncLibraryPlaylist()
    await nextTick()
    // 内容不足一屏时继续自动补齐，避免还要手动滚动才能触发加载
    const el = contentEl.value
    if (libraryHasMore.value && el && el.scrollHeight <= el.clientHeight + 20) {
      await loadLibrary(false)
    }
  } catch (e) { notify('加载作品失败：' + e.message) }
  finally { libraryLoading.value = false }
}

function onContentScroll() {
  if (currentView.value !== 'library' || !libraryHasMore.value || libraryLoading.value) return
  const el = contentEl.value
  if (el && el.scrollTop + el.clientHeight >= el.scrollHeight - 140) {
    loadLibrary(false)
  }
}

async function selectDay(day) {
  selectedDay.value = day
  stopPlay()
  await loadLibrary(true)
}

function stopPlay() {
  closePlayer()
  if (audioEl.value) { audioEl.value.pause(); audioEl.value.currentTime = 0 }
  playingUrl.value = ''
}

function showLyric(song) {
  lyricModal.value = song
}

// ---- 搜索本程序作品库歌曲（输入即搜，无按钮）----
async function doSearch() {
  const q = searchKeyword.value.trim()
  if (!q) { searchResults.value = []; searchLoading.value = false; return }
  searchLoading.value = true
  try {
    const res = await api.searchMusic(q)
    searchResults.value = res.files || []
  } catch (e) { notify('搜索失败：' + e.message) }
  finally { searchLoading.value = false }
}

function onSearchInput() {
  if (searchTimer.value) clearTimeout(searchTimer.value)
  if (!searchKeyword.value.trim()) {
    searchResults.value = []
    searchLoading.value = false
    return
  }
  searchLoading.value = true
  searchTimer.value = setTimeout(doSearch, 220)
}

function clearSearch() {
  if (searchTimer.value) clearTimeout(searchTimer.value)
  searchResults.value = []
  searchKeyword.value = ''
  searchLoading.value = false
}

// ---- 创作：DeepSeek 写词 / 每日定稿 → 妙响生成 → 自动导出 ----
const creatorOptions = ref(null)
const creatorStatus = ref(null)
const creatorBatches = ref([])
const creatorSelectedId = ref('')
const creatorLoading = ref(false)
const creatorSubmitting = ref(false)
const creatorForm = ref({
  count: 5, voice: '不限', lyric_source: 'ai', theme: '广场舞强拍',
  mode: 'formal', model: 'Sway v5.5', dedup: 'standard', preview_first: true,
})
// 创作台与定稿页共用同一平台选择状态，保持三平台分类与数量口径完全一致
const creatorPlatform = dailyPlatformFilter
const creatorPlatformLabel = computed(() =>
  creatorPlatform.value === 'all' ? '全部平台' : dailyPlatformShort(creatorPlatform.value))
const creatorSettingsOpen = ref(false)
const creatorSettingsMeta = ref(null)
const creatorSettingsForm = ref({
  deepseek_base_url: 'https://api.deepseek.com', deepseek_api_key: '',
  deepseek_model: 'deepseek-chat', miaoxiang_model: 'Sway v5.5',
  headless: true, gen_timeout_sec: 900,
})
const creatorSaving = ref(false)
const creatorTesting = ref(false)
const creatorEdit = ref(null)
const creatorSavingTrack = ref(false)
const creatorDailyTracks = ref([])
const creatorDailyLoading = ref(false)
const selectedDailyIds = ref([])
let skipDailyCountWatch = false
const playerLyricsEl = ref(null)
const player = ref({
  open: false, source: 'creator', list: [], index: -1, batchId: '', date: '', playing: false,
  currentTime: 0, duration: 0, volume: 1, muted: false, speed: 1,
  repeat: 'list', shuffle: false, tab: 'lyrics', lrc: [], activeLrc: -1,
})

const quotaBatch = computed(() => creatorBatches.value.find(b => b.quota_limit) || null)
const creatorSelected = computed(() => {
  if (!creatorBatches.value.length) return null
  return creatorBatches.value.find(b => b.id === creatorSelectedId.value) || creatorBatches.value[0]
})
// AI 写词路线：主题按当前平台过滤并标注平台前缀，与定稿路线的平台口径一致
const creatorThemeOptions = computed(() => {
  const o = creatorOptions.value
  if (!o) return []
  if (creatorForm.value.lyric_source === 'daily') {
    return (o.daily_themes || []).map(d => ({ value: d.value, label: `${d.label}（${d.count} 首）` }))
  }
  const all = o.ai_themes || []
  const p = creatorPlatform.value
  const filtered = (!p || p === 'all') ? all : all.filter(t => !t.platform || t.platform === p)
  const pool = filtered.length ? filtered : all
  return pool.map(t => ({
    value: t.value,
    label: t.platform && t.value !== '随机混合' ? `${dailyPlatformShort(t.platform)} · ${t.label}` : t.label,
  }))
})
const creatorModeOptions = computed(() => {
  if (creatorForm.value.lyric_source === 'daily') return [{ value: 'formal', label: '定稿直出（妙响生成）' }]
  return creatorOptions.value?.modes || [{ value: 'formal', label: '正式（AI 写词 + 妙响）' }]
})

// ---- 全站统一下拉框选项 ----
const libraryDayOptions = computed(() => libraryDays.value.map(d => ({ value: d.date, label: `${d.date}（${d.count} 首）` })))
const creatorVoiceOptions = computed(() => creatorOptions.value?.voices || ['不限', '男声', '女声'])
const creatorLyricSourceOptions = computed(() => creatorOptions.value?.lyric_sources || [])
const creatorModels = ref([])
const creatorModelsSource = ref('')
const creatorModelsRefreshing = ref(false)
const creatorExhaustedModels = ref([])
const creatorAutoSwitchModel = ref(true)
const creatorModelOptions = computed(() => creatorModels.value.length
  ? creatorModels.value
  : (creatorOptions.value?.model_options
    || (creatorOptions.value?.models || ['Sway v5.5']).map(m => ({ value: m, label: m }))))
const creatorAvailableModels = computed(() => creatorModelOptions.value
  .filter(o => !o.exhausted && o.value !== '自动').map(o => o.value))
const creatorAwaitingBatch = computed(() => creatorBatches.value.find(b => b.await_model) || null)
const modelSwitchPick = ref('')
let lastModelQuotaPoll = 0
watch(() => creatorAwaitingBatch.value?.id, id => {
  if (id) modelSwitchPick.value = creatorAvailableModels.value[0] || ''
})

async function refreshCreatorModels(force = false) {
  if (creatorModelsRefreshing.value) return
  creatorModelsRefreshing.value = true
  try {
    const r = await api.creatorModels(force)
    const list = r.models || []
    creatorExhaustedModels.value = r.exhausted_models || []
    creatorAutoSwitchModel.value = r.auto_switch_model !== false
    if (list.length) {
      creatorModels.value = r.model_options || list.map(m => ({ value: m, label: m }))
      creatorModelsSource.value = r.source || ''
      if (creatorOptions.value) {
        creatorOptions.value.models = list
        creatorOptions.value.model_options = creatorModels.value
        creatorOptions.value.exhausted_models = creatorExhaustedModels.value
      }
      const exhausted = new Set(creatorExhaustedModels.value)
      if (exhausted.has(creatorForm.value.model)) {
        const next = creatorAvailableModels.value[0]
        if (next) {
          creatorForm.value.model = next
          if (creatorOptions.value?.defaults) creatorOptions.value.defaults.model = next
          if (creatorSettingsForm.value) creatorSettingsForm.value.miaoxiang_model = next
          notify(`所选模型今日额度已用完，已切换为 ${next}`)
        }
      } else if (r.auto_switched) {
        const def = creatorAvailableModels.value[0] || list[0]
        if (def && creatorOptions.value?.defaults) creatorOptions.value.defaults.model = def
        if (def) creatorForm.value.model = def
        if (def && creatorSettingsForm.value) creatorSettingsForm.value.miaoxiang_model = def
        notify(`官方模型已更新，已自动切换为 ${def}`)
      }
    }
  } catch (e) { /* 平台不可达时沿用内置模型列表 */ }
  finally { creatorModelsRefreshing.value = false }
}

async function saveAutoSwitchModel() {
  try { await api.saveCreatorSettings({ auto_switch_model: creatorAutoSwitchModel.value }) }
  catch (e) { notify('保存自动切换设置失败：' + e.message, 'err') }
}

async function resetCreatorModelQuota() {
  try {
    const r = await api.creatorResetModelQuota()
    creatorExhaustedModels.value = r.exhausted_models || []
    await refreshCreatorModels(false)
    notify('已重置今日模型额度标注')
  } catch (e) { notify('重置额度标注失败：' + e.message, 'err') }
}

async function applyBatchModelSwitch(id, model) {
  if (!model) return notify('请先选择可用模型', 'err')
  try {
    await api.creatorSwitchModel(id, model)
    notify(`已切换为 ${model}，任务继续生成`)
    await loadCreatorBatches(true)
    await refreshCreatorModels(false)
  } catch (e) { notify('切换模型失败：' + e.message, 'err') }
}
const creatorDedupOptions = computed(() => creatorOptions.value?.dedup_modes || [])
const creatorHistoryOptions = computed(() => creatorBatches.value.map(b => ({ value: b.id, label: creatorBatchLabel(b) })))
const creatorSpeedOptions = [
  { value: 0.75, label: '0.75x' }, { value: 1, label: '1.0x' }, { value: 1.25, label: '1.25x' },
  { value: 1.5, label: '1.5x' }, { value: 2, label: '2.0x' },
]
const collectUserOptions = computed(() => [
  { value: '', label: '全部用户' },
  ...accounts.value.map(a => ({
    value: a.name,
    label: `${a.name}（${accountPlatforms.value.find(p => p.id === a.platform)?.label || a.platform}）`,
  })),
])
// 四平台固定中文选项（与后端 PLATFORMS 一致，不依赖账号加载结果）
const fourPlatformOptions = [
  { value: 'qishui', label: '汽水' },
  { value: 'fanqie', label: '番茄' },
  { value: 'migu', label: '咪咕' },
  { value: 'tencent', label: '腾讯' },
]
const collectPlatformOptions = [{ value: 'all', label: '全部平台' }, ...fourPlatformOptions]
// 报表筛选独立维护，不与采集平台/能力条联动
const reportPlatformOptions = [
  { value: 'all', label: '全部平台' },
  { value: 'fanqie', label: '番茄' },
  { value: 'migu', label: '咪咕' },
  { value: 'tencent', label: '腾讯' },
  { value: 'qishui', label: '汽水' },
]
const uploadPlatformOptions = fourPlatformOptions
// 仅展示真实登录记录，不手填平台账号
const loggedInBadges = computed(() => accounts.value.map(a => ({
  key: `${a.platform}_${a.id || a.name}`,
  platform: a.platform,
  label: accountPlatforms.value.find(p => p.id === a.platform)?.label || a.platform,
  name: a.name,
})))
const collectorHasAccount = computed(() => {
  const loggedIn = platformInfo.value.some(p => p.logged_in)
  if (!accounts.value.length && !loggedIn) return false
  if (collectPlatform.value === 'all') return true
  return accounts.value.some(a => a.platform === collectPlatform.value) ||
    platformInfo.value.some(p => p.id === collectPlatform.value && p.logged_in)
})
const latestCollectorResults = computed(() => {
  const job = jobs.value.find(j =>
    j.module === 'collector' && j.action === 'fetch' &&
    Array.isArray(j.result?.platform_results) && j.result.platform_results.length,
  )
  return job ? job.result.platform_results : []
})
const collectHint = computed(() => {
  const pid = collectPlatform.value
  if (pid === 'all') {
    return '依次抓取番茄 / 咪咕 / 腾讯 / 汽水数据；某平台登录态失效不影响其它平台。结果写入各平台数据目录，登录态仅保存在本机。'
  }
  const info = platformInfo.value.find(p => p.id === pid)
  if (info?.capabilities && info.capabilities.supports_fetch === false) {
    return info.reason || `${info.label}采集器尚未接入`
  }
  if (info?.reason) return info.reason
  if (pid === 'qishui') return '抓取汽水统计快照（近7天汽水播放量、热度指数与抖音联动指标）；作品数量需有效 msToken，未采集时显示「—」。'
  if (pid === 'migu') return '抓取咪咕作品的播放/点赞/收藏/评论/分享与发行状态，结果写入平台 CSV / JSON。'
  if (pid === 'tencent') return '抓取腾讯音乐人 1/7/30/90 天播放量、累计播放与昨日播放；腾讯采集暂不提供作品状态。'
  return '抓取 1/7/30/90 天作品指数及成品发行状态，结果写入平台 CSV / JSON。Cookie 自动续期。'
})
const uploaderHasAccount = computed(() =>
  !!accountStates.value[uploadPlatform.value] ||
  accounts.value.some(a => a.platform === uploadPlatform.value)
)
const customFolders = ref((() => {
  try {
    const raw = JSON.parse(localStorage.getItem('mw_custom_upload_folders') || '[]')
    return Array.isArray(raw) ? raw.filter(x => typeof x === 'string').slice(0, 8) : []
  } catch { return [] }
})())
const folderPickerBusy = ref(false)
const folderPickerOpen = ref(false)
const folderPathInput = ref('')
const uploadStartSeq = ref(1)
const folderOptions = computed(() => {
  const list = folders.value.map(f => ({ value: f.path, label: f.name }))
  const seen = new Set(list.map(x => x.value))
  for (const p of customFolders.value) {
    if (seen.has(p)) continue
    seen.add(p)
    const name = p.split(/[\\/]+/).filter(Boolean).pop() || p
    list.push({ value: p, label: `自定义 · ${name}` })
  }
  return list
})
async function applyPickedFolder(path) {
  const info = await api.inspectUploadFolder(uploadPlatform.value, path)
  selectedFolder.value = info.folder
  await nextTick()
  customFolders.value = [info.folder, ...customFolders.value.filter(p => p !== info.folder)].slice(0, 8)
  localStorage.setItem('mw_custom_upload_folders', JSON.stringify(customFolders.value))
  uploadSongs.value = info.songs || []
  uploadPanelOpen.value = true
  folderPickerOpen.value = false
  folderPathInput.value = ''
  const extra = info.warnings?.length ? `；${info.warnings.join('；')}` : ''
  notify(`已选择「${info.name}」：${info.audio_count} 个音频，可上传 ${info.total} 首${extra}`)
}
async function pickUploadFolder() {
  if (uploadRunning.value || folderPickerBusy.value) return
  folderPickerBusy.value = true
  try {
    let picked = ''
    if (window.pywebview?.api?.choose_folder) {
      picked = await window.pywebview.api.choose_folder(selectedFolder.value || '')
    }
    if (!picked) {
      folderPathInput.value = ''
      folderPickerOpen.value = true
      return
    }
    await applyPickedFolder(picked)
  } catch (e) { notify('选择文件夹失败：' + e.message, 'err') }
  finally { folderPickerBusy.value = false }
}
async function confirmManualFolder() {
  const path = folderPathInput.value.trim()
  if (!path) { notify('请输入文件夹绝对路径', 'warn'); return }
  try { await applyPickedFolder(path) }
  catch (e) { notify('文件夹校验失败：' + e.message, 'err') }
}
const uploadModeOptions = [{ value: 'fill', label: '填表（不提交）' }, { value: 'test', label: '测试前 N 首' }]
const accountPlatformOptions = computed(() => accountPlatforms.value.map(p => ({ value: p.id, label: p.label })))
const accountUserOptions = computed(() => {
  const names = historyNames(accountForm.value.platform)
  return [{ value: '', label: names.length ? '选择历史登录用户' : '暂无历史登录用户' }, ...names.map(n => ({ value: n, label: n }))]
})
const aiApiProvider = computed(() => creatorStatus.value?.deepseek?.provider || 'AI')
const aiApiLabel = computed(() => {
  if (!creatorStatus.value) return '检测中…'
  if (!creatorStatus.value.deepseek?.configured) return '未配置'
  return `已配置 · ${aiApiProvider.value}`
})
function guessAiProvider(baseUrl, model) {
  const text = `${baseUrl || ''} ${model || ''}`.toLowerCase()
  const rules = [
    ['DeepSeek', ['deepseek']], ['OpenAI', ['openai.com', 'api.openai']], ['Kimi', ['moonshot', 'kimi']],
    ['通义千问', ['dashscope', 'qwen', 'aliyuncs']], ['智谱', ['bigmodel', 'glm']],
    ['豆包', ['volcengine', 'ark.cn', 'doubao']], ['硅基流动', ['siliconflow']], ['MiniMax', ['minimax']],
    ['OpenRouter', ['openrouter']], ['Gemini', ['generativelanguage', 'gemini']],
  ]
  for (const [name, keys] of rules) if (keys.some(k => text.includes(k))) return name
  return 'OpenAI 兼容'
}
const settingsAiProvider = computed(() => guessAiProvider(
  creatorSettingsForm.value.deepseek_base_url, creatorSettingsForm.value.deepseek_model,
))
// 创作台定稿曲库按三平台分类筛选，与定稿页保持同一口径
function matchDailyPlatform(track, pid) {
  if (!pid || pid === 'all') return true
  return track.platform === pid
}
const dailyFilteredTracks = computed(() =>
  creatorDailyTracks.value.filter(t => matchDailyPlatform(t, creatorPlatform.value)))
const allDailySelected = computed(() =>
  dailyFilteredTracks.value.length > 0 && dailyFilteredTracks.value.every(t => selectedDailyIds.value.includes(t.id)))
const maxCreatorCount = computed(() => {
  if (creatorForm.value.lyric_source === 'daily') {
    if (creatorDailyTracks.value.length) return dailyFilteredTracks.value.length
    return creatorOptions.value?.daily_total || 40
  }
  return 20
})
const creatorDedupLabel = computed(() => {
  const v = creatorSelected.value?.config?.dedup || ''
  return ((creatorOptions.value?.dedup_modes || []).find(d => d.value === v) || {}).label || v
})
const creatorExportedTracks = computed(() => (creatorSelected.value?.tracks || []).filter(t => t.status === 'exported'))
const creatorTotalExported = computed(() => creatorBatches.value.reduce((n, b) => n + (b.stats?.exported || 0), 0))
const creatorTotalFailed = computed(() => creatorBatches.value.reduce((n, b) => n + (b.stats?.failed || 0), 0))
const creatorLibraryTracks = computed(() => {
  const out = []
  for (const b of creatorBatches.value) {
    for (const tr of (b.tracks || [])) {
      if (tr.status === 'exported' && tr.audio_url) {
        out.push({
          ...tr, batchId: b.id, batchDate: (b.created_at || '').slice(0, 10),
          batchTheme: b.config?.theme || '', batchCreated: b.created_ts || 0,
        })
      }
    }
  }
  out.sort((a, b) => (b.batchCreated - a.batchCreated) || (a.index - b.index))
  return out
})
const creatorFormNote = computed(() => {
  if (!creatorOptions.value) return ''
  if (creatorForm.value.lyric_source === 'daily') {
    return `${creatorPlatformLabel.value}定稿 ${dailyFilteredTracks.value.length} 首 · 已选 ${selectedDailyIds.value.length} 首，逐字演唱不改词`
  }
  const themeLabel = creatorThemeOptions.value.find(t => t.value === creatorForm.value.theme)?.label || ''
  const short = creatorPlatform.value === 'all' ? '全部平台' : dailyPlatformShort(creatorPlatform.value)
  const routeTag = themeLabel.startsWith(`${short} ·`) ? themeLabel : `${short}${themeLabel ? ' · ' + themeLabel : ''}`
  if (creatorForm.value.mode === 'direct') return `${routeTag} · 妙响直出：跳过 AI 写词，由妙响自行拟题写词并生成`
  const n = creatorOptions.value.history_title_count || 0
  return `${routeTag} · AI 写词自动规避 ${n} 个历史歌名与高频词根，先写词后妙响生成`
})
const creatorActiveCount = computed(() => creatorBatches.value.filter(b => ['queued', 'running', 'paused', 'preview'].includes(b.status)).length)
const creatorDoneCount = computed(() => creatorBatches.value.filter(b => b.status === 'done').length)
const creatorCancelledCount = computed(() => creatorBatches.value.filter(b => b.status === 'cancelled').length)
const currentTrack = computed(() => {
  const p = player.value
  return p.list[p.index] || null
})

function selectFirstDaily(n) {
  const pool = dailyFilteredTracks.value
  const k = Math.max(0, Math.min(pool.length, Number(n) || 0))
  selectedDailyIds.value = pool.slice(0, k).map(t => t.id)
}
function toggleDailyTrack(id) {
  const cur = selectedDailyIds.value.slice()
  const idx = cur.indexOf(id)
  if (idx >= 0) cur.splice(idx, 1)
  else cur.push(id)
  selectedDailyIds.value = cur
  skipDailyCountWatch = true
  creatorForm.value.count = cur.length
  nextTick(() => { skipDailyCountWatch = false })
}
function selectAllVisibleDaily() {
  selectedDailyIds.value = dailyFilteredTracks.value.map(t => t.id)
  skipDailyCountWatch = true
  creatorForm.value.count = selectedDailyIds.value.length
  nextTick(() => { skipDailyCountWatch = false })
}
function clearDailySelection() {
  selectedDailyIds.value = []
  skipDailyCountWatch = true
  creatorForm.value.count = 0
  nextTick(() => { skipDailyCountWatch = false })
}
function toggleSelectAllDaily() {
  if (allDailySelected.value) clearDailySelection()
  else selectAllVisibleDaily()
}
function dailySelectedIndex(id) {
  const i = selectedDailyIds.value.indexOf(id)
  return i >= 0 ? i + 1 : ''
}

// 切换平台时自动识别该平台定稿数量并全选，与定稿页「每日数量」口径同步
watch(creatorPlatform, () => {
  if (creatorForm.value.lyric_source === 'daily') {
    const n = dailyFilteredTracks.value.length
    skipDailyCountWatch = true
    creatorForm.value.count = n
    selectedDailyIds.value = dailyFilteredTracks.value.map(t => t.id)
    nextTick(() => { skipDailyCountWatch = false })
  } else {
    const opts = creatorThemeOptions.value
    if (opts.length && !opts.some(t => t.value === creatorForm.value.theme)) {
      creatorForm.value.theme = opts[0].value
    }
  }
})
watch(() => creatorForm.value.count, (n) => {
  if (creatorForm.value.lyric_source !== 'daily' || skipDailyCountWatch) return
  const pool = dailyFilteredTracks.value
  if ((Number(n) || 0) > pool.length) {
    skipDailyCountWatch = true
    creatorForm.value.count = pool.length
    nextTick(() => { skipDailyCountWatch = false })
    selectFirstDaily(pool.length)
    return
  }
  selectFirstDaily(n)
})

function stepCreatorField(delta) {
  const min = creatorForm.value.lyric_source === 'daily' ? 0 : 1
  const cur = Number(creatorForm.value.count) || 0
  creatorForm.value.count = Math.min(maxCreatorCount.value, Math.max(min, cur + delta))
}
function stepCreatorTimeout(delta) {
  const cur = Number(creatorSettingsForm.value.gen_timeout_sec) || 900
  creatorSettingsForm.value.gen_timeout_sec = Math.min(3600, Math.max(120, cur + delta))
}
function onCreatorSourceChange() {
  const src = creatorForm.value.lyric_source
  const o = creatorOptions.value
  creatorForm.value.mode = 'formal'
  if (src === 'daily') {
    creatorForm.value.theme = 'all'
    if (!creatorDailyTracks.value.length) loadCreatorDailyTracks()
    const n = dailyFilteredTracks.value.length
    skipDailyCountWatch = true
    creatorForm.value.count = n
    selectedDailyIds.value = dailyFilteredTracks.value.map(t => t.id)
    nextTick(() => { skipDailyCountWatch = false })
  } else {
    const opts = creatorThemeOptions.value
    creatorForm.value.theme = opts[0]?.value || o?.ai_themes?.[0]?.value || '广场舞强拍'
    selectedDailyIds.value = []
  }
}

async function enterCreator() {
  await Promise.all([loadCreatorOptions(), loadCreatorStatus(true), loadCreatorBatches(), loadCreatorDailyTracks()])
  refreshCreatorModels(false)
}

async function loadCreatorDailyTracks() {
  if (creatorDailyLoading.value) return
  creatorDailyLoading.value = true
  try {
    const r = await api.creatorDailyTracks()
    creatorDailyTracks.value = r.tracks || []
    if (creatorForm.value.lyric_source === 'daily' && !selectedDailyIds.value.length) {
      selectFirstDaily(creatorForm.value.count)
    }
  } catch (e) { /* 下一次进入创作页或刷新时重试 */ }
  finally { creatorDailyLoading.value = false }
}

async function loadCreatorOptions() {
  try {
    const o = await api.creatorOptions()
    creatorOptions.value = o
    if (!creatorForm.value.model && o.defaults?.model) creatorForm.value.model = o.defaults.model
    if (o.defaults?.model && !(o.models || []).includes(creatorForm.value.model)) creatorForm.value.model = o.defaults.model
    if ((o.exhausted_models || []).includes(creatorForm.value.model)) {
      const next = (o.model_options || []).find(x => !x.exhausted && x.value !== '自动')?.value
      if (next) creatorForm.value.model = next
    }
    creatorExhaustedModels.value = o.exhausted_models || []
    creatorAutoSwitchModel.value = o.auto_switch_model !== false
  } catch (e) { notify('加载创作选项失败：' + e.message, 'err') }
}

async function loadCreatorStatus(force = false) {
  try {
    creatorStatus.value = await api.creatorStatus(force)
    if (!force && creatorStatus.value?.miaoxiang_model && creatorForm.value.model === 'Sway v5.5') return
  } catch (e) { /* 状态轮询失败不打扰，稍后重试 */ }
}

async function loadCreatorBatches(silent = false) {
  if (!silent) creatorLoading.value = true
  try {
    const r = await api.creatorBatches()
    creatorBatches.value = r.batches || []
    if (!creatorSelectedId.value && creatorBatches.value.length) creatorSelectedId.value = creatorBatches.value[0].id
    if (creatorSelectedId.value && !creatorBatches.value.some(b => b.id === creatorSelectedId.value)) {
      creatorSelectedId.value = creatorBatches.value[0]?.id || ''
    }
  } catch (e) { if (!silent) notify('加载创作任务失败：' + e.message, 'err') }
  finally { creatorLoading.value = false }
}

function creatorStatusClass(status) {
  return { running: 'running', queued: '', paused: 'paused', preview: 'paused', done: 'succeeded', failed: 'failed', cancelled: 'cancelled' }[status] ?? ''
}
function creatorBatchLabel(b) {
  const t = (b.created_at || '').slice(5, 16)
  return `${t} · ${b.display} · 已导出 ${b.stats?.exported ?? 0}/${b.stats?.total ?? 0} · ${b.status_label || b.status}`
}
function formatElapsed(sec) {
  const s = Math.max(0, Number(sec) || 0)
  const m = Math.floor(s / 60)
  const r = s % 60
  return m > 0 ? `${m} 分 ${r} 秒` : `${r} 秒`
}
function creatorStepClass(b, n) { return creatorStepState(b, n) }
function creatorStepState(b, n) {
  if (!b) return 'pending'
  const st = b.status
  const stats = b.stats || {}
  const total = stats.total || 0
  if (n === 1) {
    if (st === 'queued') return 'pending'
    if (st === 'preview' || stats.planned >= total) return 'done'
    if (st === 'running' || st === 'paused') return 'active'
    return stats.planned > 0 ? 'done' : (st === 'failed' ? 'failed' : 'pending')
  }
  if (n === 2) {
    if (st === 'preview') return 'pending'
    if (st === 'running' || st === 'paused') return 'active'
    if (stats.exported > 0 || stats.failed > 0) return stats.exported > 0 ? 'done' : 'failed'
    return st === 'failed' ? 'failed' : 'pending'
  }
  if (n === 3) {
    if (stats.in_flight > 0 || (st === 'running' && stats.planned > 0 && stats.exported < total)) return stats.exported > 0 ? 'active' : 'pending'
    if (stats.exported > 0) return st === 'running' || st === 'paused' ? 'active' : 'done'
    return st === 'failed' ? 'failed' : 'pending'
  }
  if (n === 4) {
    if (st === 'done') return 'done'
    if (st === 'failed') return 'failed'
    return 'pending'
  }
  return 'pending'
}
function creatorStepText(b, n) {
  if (!b) return '等待'
  const st = b.status
  const stats = b.stats || {}
  const total = stats.total || 0
  const state = creatorStepState(b, n)
  if (n === 1) {
    if (st === 'queued') return '等待'
    if (st === 'running' && stats.planned < total) return `写词中 ${stats.current || 1}/${total}`
    if (state === 'done') return `写词完成 ${stats.planned}/${total}`
    if (state === 'failed') return '写词失败'
    return '等待'
  }
  if (n === 2) {
    if (st === 'preview') return '等待确认'
    if (st === 'queued') return '等待'
    if (state === 'active') return `在制 ${stats.in_flight}${stats.current ? ' · 第 ' + stats.current + ' 首' : ''}`
    if (state === 'done') return `已生成 ${stats.exported}`
    if (state === 'failed') return '未完成'
    return '等待'
  }
  if (n === 3) {
    if (stats.exported > 0) return `${stats.exported} 首已导出`
    if (state === 'failed') return '未导出'
    return '等待'
  }
  if (st === 'done') return stats.failed > 0 ? `完成（失败 ${stats.failed}）` : '完成'
  if (st === 'failed') return '失败'
  if (st === 'cancelled') return '已取消'
  return '等待'
}

async function submitCreator() {
  const f = creatorForm.value
  if (f.lyric_source === 'ai' && !creatorThemeOptions.value.some(t => t.value === f.theme)) {
    notify('请选择主题类型', 'warn'); return
  }
  if (f.lyric_source === 'ai' && f.mode === 'formal' && !creatorStatus.value?.deepseek?.configured) {
    notify('AI 写词需要先在设置里配置 AI API Key', 'warn')
    await openCreatorSettings()
    return
  }
  const payload = {
    count: f.count, voice: f.voice, theme: f.theme, lyric_source: f.lyric_source,
    platform: creatorPlatform.value,
    mode: f.mode, model: f.model, dedup: f.dedup, preview_first: f.preview_first,
  }
  if (f.lyric_source === 'daily') {
    if (!selectedDailyIds.value.length) { notify('请至少点选 1 首定稿曲目', 'warn'); return }
    payload.daily_ids = selectedDailyIds.value.slice()
    payload.count = selectedDailyIds.value.length
  } else {
    if (!Number.isInteger(f.count) || f.count < 1) { notify('数量需为正整数', 'warn'); return }
    if (f.count > maxCreatorCount.value) { notify(`当前主题最多可选 ${maxCreatorCount.value} 首`, 'warn'); return }
  }
  creatorSubmitting.value = true
  try {
    const res = await api.createCreatorBatch(payload)
    creatorSelectedId.value = res.batch.id
    await loadCreatorBatches(true)
    notify(`已加入队列：${res.batch.display}`)
  } catch (e) { notify('加入队列失败：' + e.message, 'err', 5000) }
  finally { creatorSubmitting.value = false }
}

async function creatorAction(fn, okMsg) {
  try {
    await fn()
    if (okMsg) notify(okMsg)
    await loadCreatorBatches(true)
  } catch (e) { notify(e.message, 'err', 4500) }
}
function pauseCreator(b) { return creatorAction(() => api.creatorPause(b.id), '已请求暂停，当前这首完成后停在下一首前') }
function resumeCreator(b) { return creatorAction(() => api.creatorResume(b.id), '已继续执行') }
function stopCreator(b) { return creatorAction(() => api.creatorStop(b.id), '已请求停止') }
function confirmCreator(b) { return creatorAction(() => api.creatorConfirm(b.id), '已确认选题，开始妙响生成') }
function retryCreator(b) { return creatorAction(() => api.creatorRetry(b.id), '已重新排队，复用原批次继续生成') }
async function removeCreator(b) {
  if (!b) return
  if (['running', 'paused', 'preview'].includes(b.status)) { notify('运行中的任务请先停止，再移除', 'warn'); return }
  creatorAction(() => api.deleteCreatorBatch(b.id), `已移除 ${b.display}`)
}
async function clearCreatorFinished() {
  try {
    const r = await api.clearCreatorFinished()
    await loadCreatorBatches(true)
    notify(`已清空 ${r.removed ?? 0} 条已结束任务`)
  } catch (e) { notify('清空失败：' + e.message, 'err') }
}
async function exportCreatorReport(b) {
  if (!b) return
  try {
    const r = await api.creatorExportReport(b.id)
    notify(`报告已保存：本批文件夹 ${b.id} / report.txt`)
  } catch (e) { notify('导出报告失败：' + e.message, 'err') }
}
async function openCreatorSettings() {
  try {
    const s = await api.creatorSettings()
    creatorSettingsMeta.value = s
    creatorSettingsForm.value = {
      deepseek_base_url: s.deepseek_base_url || 'https://api.deepseek.com',
      deepseek_api_key: '',
      deepseek_model: s.deepseek_model || 'deepseek-chat',
      miaoxiang_model: s.miaoxiang_model || 'Sway v5.5',
      auto_switch_model: s.auto_switch_model !== false,
      headless: s.headless !== false,
      gen_timeout_sec: s.gen_timeout_sec || 900,
    }
    creatorSettingsOpen.value = true
  } catch (e) { notify('读取创作设置失败：' + e.message, 'err') }
}
async function saveCreatorSettings(silent = false) {
  creatorSaving.value = true
  try {
    const body = { ...creatorSettingsForm.value }
    if (!body.deepseek_api_key.trim()) delete body.deepseek_api_key
    const s = await api.saveCreatorSettings(body)
    creatorSettingsMeta.value = s
    creatorSettingsForm.value.deepseek_api_key = ''
    if (!silent) {
      creatorSettingsOpen.value = false
      notify('创作设置已保存')
    }
    await loadCreatorStatus(true)
    creatorAutoSwitchModel.value = s.auto_switch_model !== false
    if (creatorOptions.value) creatorOptions.value.defaults.model = s.miaoxiang_model || creatorOptions.value.defaults.model
    return true
  } catch (e) { notify('保存失败：' + e.message, 'err'); return false }
  finally { creatorSaving.value = false }
}
async function testCreatorDeepseek() {
  creatorTesting.value = true
  try {
    const saved = await saveCreatorSettings(true)
    if (!saved) return
    const r = await api.testCreatorDeepseek()
    const provider = aiApiProvider.value || 'AI API'
    notify(r.ok ? `${provider} 连接正常` : `${provider} 未返回预期结果`, r.ok ? 'ok' : 'warn')
  } catch (e) { notify('AI API 测试失败：' + e.message, 'err', 5000) }
  finally { creatorTesting.value = false }
}

function openTrackEdit(batch, tr) {
  creatorEdit.value = { batchId: batch.id, index: tr.index, id: tr.id, title: tr.title || '', lyrics: tr.lyrics || '' }
}
async function saveTrackEdit() {
  const e = creatorEdit.value
  if (!e) return
  if (!e.title.trim()) { notify('歌名不能为空', 'warn'); return }
  if (!e.lyrics.trim()) { notify('歌词不能为空', 'warn'); return }
  creatorSavingTrack.value = true
  try {
    const res = await api.updateCreatorTrack(e.batchId, e.index, { title: e.title.trim(), lyrics: e.lyrics })
    const idx = creatorBatches.value.findIndex(b => b.id === e.batchId)
    if (idx >= 0) creatorBatches.value[idx] = res.batch
    creatorEdit.value = null
    notify(`已更新 ${e.id}《${e.title.trim()}》`)
  } catch (err) { notify('保存失败：' + err.message, 'err') }
  finally { creatorSavingTrack.value = false }
}

// ---- 共用播放器（右侧抽屉：创作与作品库共用同一套播放状态/音频元素） ----
function parseDurationText(text) {
  const m = /(\d+):(\d+)/.exec(text || '')
  return m ? Number(m[1]) * 60 + Number(m[2]) : 0
}
function fmtSec(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
function parseLrc(lrc, fallback) {
  const out = []
  const text = String(lrc || '').replace(/\r/g, '')
  if (text.trim()) {
    const re = /\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]/g
    for (const line of text.split('\n')) {
      const times = []
      let m
      re.lastIndex = 0
      while ((m = re.exec(line)) !== null) {
        const frac = m[3] ? Number('0.' + m[3]) : 0
        times.push(Number(m[1]) * 60 + Number(m[2]) + frac)
      }
      const body = line.replace(re, '').trim()
      if (!body || !times.length) continue
      for (const t of times) out.push({ time: t, text: body })
    }
    out.sort((a, b) => a.time - b.time)
  }
  if (!out.length && fallback) {
    for (const line of String(fallback).replace(/\r/g, '').split('\n')) {
      const t = line.trim()
      if (t) out.push({ time: -1, text: t })
    }
  }
  return out
}
function isTrackPlaying(tr) {
  return !!tr && player.value.open && playingUrl.value === tr.audio_url && player.value.playing
}
function updateActiveLrc(t) {
  const p = player.value
  if (!p.lrc.length || p.lrc[0].time < 0) return
  let idx = -1
  for (let i = 0; i < p.lrc.length; i++) {
    if (p.lrc[i].time <= t + 0.08) idx = i
    else break
  }
  if (idx !== p.activeLrc) {
    p.activeLrc = idx
    nextTick(() => {
      const box = playerLyricsEl.value
      if (!box) return
      const active = box.querySelector('.active')
      if (active) box.scrollTo({ top: Math.max(0, active.offsetTop - box.clientHeight / 2 + active.clientHeight / 2), behavior: 'smooth' })
    })
  }
}
// 把创作曲目 / 作品库歌曲统一成播放器可消费的轨道结构
function toPlayerTrack(t, source) {
  return {
    ...t,
    source,
    title: t.title || t.name || '未命名',
    audio_url: t.audio_url || t.play_url || '',
    cover_url: t.cover_url || '',
    duration: t.duration || '',
    genre: t.genre || t.type || '',
    type: t.type || t.genre || '',
    voice: t.voice || '',
    date: t.date || t.batchDate || '',
    batchDate: t.batchDate || '',
    batchTheme: t.batchTheme || '',
    lyric: t.lyric || t.lrc || t.lyrics || '',
    lrc: t.lrc || '',
    lyrics: t.lyrics || '',
  }
}
function loadAndPlayCurrent() {
  const p = player.value
  const tr = p.list[p.index]
  if (!tr || !tr.audio_url) return
  playingUrl.value = tr.audio_url
  p.currentTime = 0
  p.activeLrc = -1
  p.duration = parseDurationText(tr.duration)
  p.lrc = parseLrc(tr.lrc || tr.lyric, tr.lyrics || tr.lyric)
  const el = audioEl.value
  if (!el) return
  el.src = tr.audio_url
  el.playbackRate = p.speed
  el.volume = p.muted ? 0 : p.volume
  el.play().then(() => { p.playing = true }).catch(() => { p.playing = false })
  if (p.tab === 'lyrics') nextTick(() => { const box = playerLyricsEl.value; if (box) box.scrollTop = 0 })
}
function openPlayer(list, idx, meta = {}) {
  if (!list.length || idx < 0) return
  const p = player.value
  p.list = list.map(t => toPlayerTrack(t, meta.source || 'creator'))
  p.index = idx
  p.source = meta.source || 'creator'
  p.batchId = meta.batchId || ''
  p.date = meta.date || ''
  p.open = true
  p.currentTime = 0
  loadAndPlayCurrent()
}
function playCreatorTrack(batch, tr) {
  const list = (batch.tracks || [])
    .filter(t => t.status === 'exported' && t.audio_url)
    .map(t => ({ ...t, batchId: batch.id, batchDate: (batch.created_at || '').slice(0, 10), batchTheme: batch.config?.theme || '' }))
  const idx = list.findIndex(t => t.index === tr.index)
  if (idx < 0) return
  openPlayer(list, idx, { source: 'creator', batchId: batch.id, date: (batch.created_at || '').slice(0, 10) })
}
function toggleCreatorTrack(batch, tr) {
  const p = player.value
  if (p.open && currentTrack.value && playingUrl.value === tr.audio_url) {
    playerTogglePlay()
    return
  }
  playCreatorTrack(batch, tr)
}
function playLibraryTrack(idx) {
  const list = creatorLibraryTracks.value.slice()
  const tr = list[idx]
  if (!tr) return
  if (player.value.open && playingUrl.value === tr.audio_url) {
    playerTogglePlay()
    return
  }
  openPlayer(list, idx, { source: 'creator', batchId: tr.batchId, date: tr.batchDate })
}
// 作品库歌曲行 / 播放按钮：以当前已加载的 librarySongs 作为播放列表打开共用播放器
function playLibrarySong(song) {
  if (!song || !song.audio_url) { notify('该歌曲暂无音频', 'warn'); return }
  if (player.value.open && playingUrl.value === song.audio_url) {
    playerTogglePlay()
    return
  }
  const list = librarySongs.value.length ? librarySongs.value : [song]
  const idx = list.findIndex(s => s.audio_url === song.audio_url)
  openPlayer(list, idx >= 0 ? idx : 0, { source: 'library', date: song.date || selectedDay.value })
}
// 搜索结果：同样接入共用播放器，避免双音频实例
function playSearchResult(file) {
  if (!file || !file.play_url) return
  if (player.value.open && playingUrl.value === file.play_url) {
    playerTogglePlay()
    return
  }
  const list = searchResults.value.map(f => ({
    ...f, title: f.name, audio_url: f.play_url, date: f.date, genre: f.genre, lyric: '',
  }))
  const idx = list.findIndex(f => f.audio_url === file.play_url)
  openPlayer(list, idx >= 0 ? idx : 0, { source: 'search', date: file.date || '' })
}
// 仅同步作品库来源的播放列表；搜索结果独立播放，不随 librarySongs 分页变化
function syncLibraryPlaylist() {
  const p = player.value
  if (!p.open || p.source !== 'library') return
  const cur = p.list[p.index]
  const key = cur?.audio_url || playingUrl.value
  const next = librarySongs.value.map(t => toPlayerTrack(t, 'library'))
  let idx = next.findIndex(t => t.audio_url === key)
  if (idx < 0) {
    // 当前曲目不在重置后的列表（如从第二页切回作品库）：
    // 若仍为该曲目发声，则保留其于列表首位，保证 currentTrack / playingUrl / audio.src 一致；
    // 否则统一 stopPlay 清理，杜绝抽屉消失但音频仍在后台播放。
    if (cur?.audio_url && cur.audio_url === playingUrl.value) {
      next.unshift(cur)
      idx = 0
    } else {
      stopPlay()
      return
    }
  }
  p.list = next
  p.index = idx
}
function playerTogglePlay() {
  const p = player.value
  const tr = currentTrack.value
  if (!tr) return
  const el = audioEl.value
  if (playingUrl.value === tr.audio_url && el) {
    if (el.paused) el.play().catch(() => {})
    else el.pause()
  } else {
    loadAndPlayCurrent()
  }
}
function playerPickNext(dir) {
  const p = player.value
  if (!p.list.length) return
  if (p.shuffle && p.list.length > 1) {
    let n = p.index
    while (n === p.index) n = Math.floor(Math.random() * p.list.length)
    p.index = n
  } else {
    p.index = (p.index + dir + p.list.length) % p.list.length
  }
  loadAndPlayCurrent()
}
function playerPrev() { playerPickNext(-1) }
function playerNext() { playerPickNext(1) }
function playerJump(i) {
  const p = player.value
  if (i < 0 || i >= p.list.length) return
  p.index = i
  loadAndPlayCurrent()
}
function onSeekInput(ev) {
  const val = Number(ev.target.value) || 0
  const el = audioEl.value
  if (el && currentTrack.value && playingUrl.value === currentTrack.value.audio_url) {
    try { el.currentTime = val } catch (e) { /* ignore */ }
  }
  player.value.currentTime = val
  updateActiveLrc(val)
}
function onAudioTimeUpdate() {
  const el = audioEl.value
  const p = player.value
  const tr = currentTrack.value
  if (!el || !tr || !p.open || playingUrl.value !== tr.audio_url) return
  p.currentTime = el.currentTime || 0
  if (Number.isFinite(el.duration) && el.duration > 0) p.duration = el.duration
  updateActiveLrc(p.currentTime)
}
function onAudioMeta() {
  const el = audioEl.value
  const p = player.value
  if (el && currentTrack.value && p.open && Number.isFinite(el.duration) && el.duration > 0) p.duration = el.duration
}
function onAudioPlay() {
  const p = player.value
  if (currentTrack.value && p.open && playingUrl.value === currentTrack.value.audio_url) p.playing = true
}
function onAudioPause() {
  const p = player.value
  if (currentTrack.value && p.open && playingUrl.value === currentTrack.value.audio_url) p.playing = false
}
function setPlayerVolume(ev) {
  const p = player.value
  const val = Math.max(0, Math.min(1, Number(ev.target.value)))
  p.volume = val
  p.muted = val === 0
  if (audioEl.value) { audioEl.value.volume = val; audioEl.value.muted = p.muted }
}
function togglePlayerMute() {
  const p = player.value
  p.muted = !p.muted
  if (audioEl.value) audioEl.value.muted = p.muted
}
function setPlayerSpeed(ev) {
  const p = player.value
  const val = Number(typeof ev === 'object' && ev?.target ? ev.target.value : ev) || 1
  p.speed = val
  if (audioEl.value) audioEl.value.playbackRate = val
}
const playerRepeatLabels = { list: '列表循环', one: '单曲循环', order: '顺序播放' }
function cyclePlayerRepeat() {
  const p = player.value
  p.repeat = p.repeat === 'list' ? 'one' : p.repeat === 'one' ? 'order' : 'list'
  notify('播放模式：' + playerRepeatLabels[p.repeat], 'info', 1600)
}
function togglePlayerShuffle() {
  const p = player.value
  p.shuffle = !p.shuffle
  notify(p.shuffle ? '随机播放已开启' : '随机播放已关闭', 'info', 1600)
}
function seekLrcLine(item) {
  if (!item || item.time < 0) return
  const el = audioEl.value
  if (el && currentTrack.value && playingUrl.value === currentTrack.value.audio_url) {
    try { el.currentTime = item.time } catch (e) { /* ignore */ }
  }
  player.value.currentTime = item.time
  updateActiveLrc(item.time)
}
function switchPlayerTab(tab) {
  player.value.tab = tab
  if (tab === 'lyrics') nextTick(() => updateActiveLrc(player.value.currentTime))
}
function closePlayer() {
  const p = player.value
  if (currentTrack.value && playingUrl.value === currentTrack.value.audio_url) {
    if (audioEl.value) audioEl.value.pause()
    playingUrl.value = ''
  }
  p.open = false
  p.playing = false
  p.list = []
  p.index = -1
  p.currentTime = 0
  p.duration = 0
  p.lrc = []
  p.activeLrc = -1
}
function onAudioEnded() {
  const tr = currentTrack.value
  const p = player.value
  if (!tr || !p.open || playingUrl.value !== tr.audio_url) {
    playingUrl.value = ''
    return
  }
  if (p.repeat === 'one') {
    const el = audioEl.value
    if (el) { el.currentTime = 0; el.play().catch(() => {}) }
    return
  }
  if (p.repeat === 'order' && !p.shuffle && p.index >= p.list.length - 1) {
    p.playing = false
    playingUrl.value = ''
    p.currentTime = 0
    return
  }
  playerPickNext(1)
}

async function onViewChange(id) {
  currentView.value = id
  if (id !== 'creator' && id !== 'library' && player.value.open) closePlayer()
  if (id === 'library') {
    await loadLibraryDays()
    if (selectedDay.value) await loadLibrary(true)
  } else if (id === 'pipeline') {
    await loadDailyTracks()
  } else if (id === 'creator') {
    await enterCreator()
  } else if (id === 'uploader') {
    await loadUploaderSession()
  }
}

function onWebviewReady() {
  isDesktop.value = true
  window.pywebview?.api?.ping?.()
  syncMaximized()
}

onMounted(() => {
  Promise.allSettled([refresh(), loadLibraryDays(), loadDailyTracks(), loadAccounts()]).finally(() => {
    bootLoading.value = false
  })
  pollTimer.value = setInterval(refresh, 3000)
  window.addEventListener('pywebviewready', onWebviewReady)
  if (window.pywebview) onWebviewReady()
  // 以服务端配置为准（不覆盖用户已保存的主题）
  loadAppSettings()
})
onUnmounted(() => {
  if (pollTimer.value) clearInterval(pollTimer.value)
  if (searchTimer.value) clearTimeout(searchTimer.value)
  if (themeTransitionTimer) clearTimeout(themeTransitionTimer)
  document.documentElement.classList.remove('theme-transition')
  window.removeEventListener('pywebviewready', onWebviewReady)
})
</script>

<template>
  <div class="shell">
    <!-- 左侧：按模块分组导航；点击顶部音乐图标可折叠为仅图标 -->
    <aside :class="['sidebar', { collapsed: sidebarCollapsed }]">
      <button class="brand" :title="sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'" @click="toggleSidebar">
        <span class="brand-mark" v-html="uiIconSvg('music', 24)"></span>
        <span class="brand-title">Music</span>
      </button>
      <div class="nav-groups">
        <div v-for="group in navGroups" :key="group.title" class="nav-group">
          <button v-for="item in group.items" :key="item.id"
            :class="['nav-item', { active: currentView === item.id }]"
            :title="sidebarCollapsed ? item.label : ''"
            @click="onViewChange(item.id)">
            <span class="nav-icon" v-html="navIconSvg(item.icon)"></span>
            <span>{{ item.label }}</span>
            <span v-if="item.id === 'jobs' && runningJobs.length" class="badge">{{ runningJobs.length }}</span>
          </button>
        </div>
      </div>
      <div class="side-foot" :title="sidebarCollapsed ? (health?.ok ? 'Running' : 'Offline') : ''">
        <div class="status-dot" :class="health?.ok ? 'on' : 'off'"></div>
        <span>{{ health?.ok ? 'Running' : 'Offline' }}</span>
      </div>
    </aside>

    <main class="main">
      <!-- 自绘窗口栏：颜色完全跟随主题，替代系统原生标题栏 -->
      <header class="topbar">
        <div class="window-drag pywebview-drag-region">
          <h1>{{ currentTitle }}</h1>
        </div>
        <div class="topbar-actions">
          <div class="tool-group">
            <button class="icon-btn" :title="nightMode ? '切换日间模式' : '切换夜间护眼模式'"
              @click="toggleTheme" v-html="uiIconSvg(nightMode ? 'sun' : 'moon')"></button>
            <button class="icon-btn" title="刷新" @click="refresh" v-html="uiIconSvg('refresh')"></button>
          </div>
          <template v-if="isDesktop">
            <span class="topbar-sep"></span>
            <div class="win-group">
              <button class="icon-btn win-btn" title="最小化" @click="winMinimize" v-html="uiIconSvg('minimize', 15)"></button>
              <button class="icon-btn win-btn" :title="isMaximized ? '还原' : '最大化'" @click="winMaximize"
                v-html="uiIconSvg(isMaximized ? 'restore' : 'maximize', 15)"></button>
              <button class="icon-btn win-btn close" title="关闭" @click="winClose" v-html="uiIconSvg('close', 15)"></button>
            </div>
          </template>
        </div>
      </header>

      <div class="content" ref="contentEl" @scroll="onContentScroll">
        <!-- ============ 总览：卡片模块化（快速操作在上，播放概览在下） ============ -->
        <template v-if="currentView === 'overview'">
          <!-- 卡片 1：快速操作 -->
          <section class="card">
            <div class="card-head"><span class="card-title">快速操作</span></div>
            <div class="quick-grid">
              <button class="quick" :disabled="quickFetching" @click="quickFetch">
                <span class="quick-icon" v-html="navIconSvg('download')"></span>
                <b>抓数据</b><span>{{ quickFetching ? '采集中…' : '采集作品指数' }}</span>
              </button>
              <button class="quick" :class="{ active: quickProducer }" @click="startQuickProduce">
                <span class="quick-icon" v-html="navIconSvg('sparkles')"></span>
                <b>出歌</b>
                <span>{{ quickProducer
                  ? `自动制作中 ${quickProducer.stats?.exported ?? 0}/${quickProducer.stats?.total ?? 0} 首`
                  : `按每日定稿自动制作 ${quickSongCount} 首` }}</span>
                <span v-if="quickProducer" class="quick-progress"><i :style="{ width: (quickProducer.percent ?? 0) + '%' }"></i></span>
              </button>
              <button class="quick" @click="quickUpload">
                <span class="quick-icon" v-html="navIconSvg('upload')"></span>
                <b>上传</b><span>批量填表发布</span>
              </button>
              <button class="quick" @click="onViewChange('library')">
                <span class="quick-icon" v-html="navIconSvg('photo')"></span>
                <b>作品库</b><span>查看当日成品</span>
              </button>
            </div>
          </section>

          <!-- 卡片 2：播放数据概览（1/7/30/90 天） -->
          <section class="card">
            <div class="card-head">
              <div class="head-left">
                <span class="card-title">播放数据概览</span>
                <div class="platform-tabs">
                  <button v-for="p in dashPlatforms" :key="p.id"
                    :class="['plat-tab', { active: playbackPlatform === p.id }]"
                    @click="switchPlaybackPlatform(p.id)">{{ p.label }}</button>
                </div>
              </div>
              <span class="card-meta">{{ playback?.date || '—' }} 统计</span>
            </div>
            <div v-if="bootLoading || playbackLoading" class="play-grid">
              <div v-for="n in 4" :key="n" class="play-item skel-play-card">
                <div class="skel skel-line" style="width: 45%"></div>
                <div class="skel skel-line" style="height: 26px; width: 62%"></div>
              </div>
            </div>
            <div v-else-if="playback?.available === false" class="play-grid">
              <div class="play-item works-unavailable">
                <div class="play-label">播放数据不可用</div>
                <div class="play-value unavailable-reason">{{ playback.reason || '暂无播放数据' }}</div>
              </div>
            </div>
            <div v-else class="play-grid">
              <div v-for="c in (playback?.cards || [])" :key="c.label" class="play-item">
                <div class="play-label">{{ c.label }}</div>
                <div class="play-value">
                  {{ c.value.toLocaleString('zh-CN', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) }}
                  <span v-if="c.delta !== null" class="delta" :class="c.delta >= 0 ? 'up' : 'down'">
                    {{ c.delta >= 0 ? '↑' : '↓' }}{{ Math.abs(c.delta) }}%
                  </span>
                </div>
              </div>
              <div v-if="!playback?.cards?.length" class="empty">暂无播放数据</div>
            </div>
          </section>

          <!-- 卡片 3：作品总览（成品发行状态） -->
          <section class="card">
            <div class="card-head">
              <div class="head-left">
                <span class="card-title">作品总览</span>
                <div class="platform-tabs">
                  <button v-for="p in dashPlatforms" :key="p.id"
                    :class="['plat-tab', { active: worksPlatform === p.id }]"
                    @click="switchWorksPlatform(p.id)">{{ p.label }}</button>
                </div>
              </div>
              <span class="card-meta">{{ platformLabel(worksPlatform) }}平台 · {{ worksStatus?.available === false ? '不可用' : `共 ${worksStatus?.all ?? 0}` }} · {{ worksStatus?.updated_at || '待采集' }}</span>
            </div>
            <div v-if="bootLoading || worksLoading" class="play-grid">
              <div v-for="n in 4" :key="n" class="play-item skel-play-card">
                <div class="skel skel-line" style="width: 38%"></div>
                <div class="skel skel-line" style="height: 26px; width: 54%"></div>
              </div>
            </div>
            <div v-else-if="worksStatus?.available === false" class="play-grid">
              <div class="play-item works-unavailable">
                <div class="play-label"><span class="work-dot" :class="workStatusClass('不可用')"></span>作品状态不可用</div>
                <div class="play-value unavailable-reason">{{ worksStatus.reason || `${platformLabel(worksPlatform)}采集暂不提供作品状态` }}</div>
              </div>
            </div>
            <div v-else class="play-grid">
              <div v-for="s in (worksStatus?.statuses || [])" :key="s.label" class="play-item">
                <div class="play-label"><span class="work-dot" :class="workStatusClass(s.label)"></span>{{ s.label }}</div>
                <div class="play-value">{{ s.count.toLocaleString('zh-CN') }}</div>
              </div>
            </div>
          </section>
        </template>

        <!-- ============ 作品库：一个大卡片 ============ -->
        <template v-else-if="currentView === 'library'">
          <section class="card">
            <div class="card-head">
              <div class="head-left">
                <span class="card-title">作品库</span>
                <span class="card-meta">显示 {{ librarySongs.length }}/{{ libraryTotal }} 首 · 共 {{ libraryDays.length }} 天</span>
              </div>
              <button class="btn tiny lib-add-btn" title="添加歌曲到作品库" @click="openAddSongs">
                <span v-html="actIconSvg('upload', 14)"></span> 添加歌曲
              </button>
            </div>

            <!-- 日期靠左，搜索靠右；结果在工具栏下方展示 -->
            <div class="lib-toolbar">
              <UiSelect v-model="selectedDay" class="day-select" :options="libraryDayOptions" placeholder="选择日期" @change="selectDay" />
              <div class="lib-search">
                <span class="lib-search-icon" v-html="actIconSvg('search', 15)"></span>
                <input v-model="searchKeyword" class="search-input"
                  placeholder="搜索本程序歌曲…" @input="onSearchInput" />
                <button v-if="searchKeyword" class="lib-search-clear" title="清空搜索" @click="clearSearch"
                  v-html="actIconSvg('close', 13)"></button>
              </div>
            </div>

            <div v-if="searchLoading" class="search-results skel-list">
              <div v-for="n in 2" :key="n" class="skel-row">
                <div class="skel skel-cover"></div>
                <div class="skel-row-body">
                  <div class="skel skel-line" style="width: 36%"></div>
                  <div class="skel skel-line" style="width: 24%"></div>
                </div>
              </div>
            </div>
            <div v-else-if="searchResults.length" class="search-results">
              <div v-for="(f, idx) in searchResults" :key="idx" class="song-row">
                <div class="song-cover">
                  <img v-if="f.cover_url" :src="f.cover_url" :alt="f.name" loading="lazy" />
                  <div v-else class="cover-ph">♫</div>
                </div>
                <div class="song-info">
                  <div class="song-title">{{ f.name }}</div>
                  <div class="song-meta">{{ f.date }} · {{ f.duration || f.genre || '本程序歌曲' }}</div>
                </div>
                <div class="song-actions">
                  <button class="icon-act" :class="{ primary: isTrackPlaying({ audio_url: f.play_url }) }"
                    :title="isTrackPlaying({ audio_url: f.play_url }) ? '暂停' : '播放'" @click.stop="playSearchResult(f)"
                    v-html="actIconSvg(isTrackPlaying({ audio_url: f.play_url }) ? 'pause' : 'play', 14)"></button>
                </div>
              </div>
            </div>
            <div v-else-if="searchKeyword.trim()" class="empty">未找到匹配歌曲</div>

            <!-- 作品行列表 -->
            <div class="song-list">
              <div v-for="s in librarySongs" :key="s.seq" :class="['song-row', { playing: isTrackPlaying(s) || (player.open && player.source === 'library' && playingUrl === s.audio_url) }]"
                @click="playLibrarySong(s)">
                <div class="song-cover">
                  <img v-if="s.cover_url" :src="s.cover_url" :alt="s.title" loading="lazy" />
                  <div v-else class="cover-ph">无封面</div>
                  <span class="song-seq">{{ String(s.seq).padStart(2, '0') }}</span>
                </div>
                <div class="song-info">
                  <div class="song-title">{{ s.title }}</div>
                  <div class="song-meta">{{ s.duration }} · {{ s.status }} · 歌词 {{ s.lyrics_chars ?? 0 }} 字 · {{ s.created_at || s.date }}</div>
                  <div class="song-genre" :title="s.genre">{{ s.genre }}</div>
                </div>
                <div class="song-actions">
                  <button class="icon-act" :class="{ primary: isTrackPlaying(s) }"
                    :title="isTrackPlaying(s) ? '暂停' : '播放'" @click.stop="playLibrarySong(s)"
                    v-html="actIconSvg(isTrackPlaying(s) ? 'pause' : 'play', 14)"></button>
                  <button class="icon-act lyric-word" title="查看歌词" @click.stop="showLyric(s)">词</button>
                  <button class="icon-act danger" title="删除歌曲" @click.stop="askDeleteLibrarySong(s)" v-html="actIconSvg('trash', 14)"></button>
                </div>
              </div>
              <div v-if="libraryLoading || bootLoading" class="skel-list">
                <div v-for="n in 4" :key="n" class="skel-row">
                  <div class="skel skel-cover"></div>
                  <div class="skel-row-body">
                    <div class="skel skel-line" style="width: 28%"></div>
                    <div class="skel skel-line" style="width: 18%"></div>
                    <div class="skel skel-line" style="width: 40%"></div>
                  </div>
                  <div class="skel-row-actions">
                    <div class="skel skel-pill"></div><div class="skel skel-pill"></div>
                  </div>
                </div>
              </div>
              <div v-else-if="!librarySongs.length" class="empty">该日期暂无作品</div>
            </div>
          </section>
        </template>

        <!-- ============ 创作：AI 写词 / 每日定稿 → 妙响生成 → 自动导出 ============ -->
        <template v-else-if="currentView === 'creator'">
          <!-- 创作台：卡片模块化参数区 -->
          <section class="card creator-top">
            <div class="card-head">
              <div class="head-left">
                <span class="card-title">创作台</span>
                <span class="creator-pill" :class="{ on: creatorStatus?.deepseek?.configured }">AI API：{{ aiApiLabel }}</span>
                <span v-if="creatorForm.lyric_source === 'daily' && !creatorStatus?.deepseek?.configured" class="creator-pill">定稿直出无需 AI API Key</span>
                <span class="creator-pill" :class="{ on: creatorStatus?.qishui?.logged_in }">
                  妙响：{{ creatorStatus?.qishui?.logged_in ? '已登录 ' + creatorStatus.qishui.name : '未登录' }}
                </span>
              </div>
              <div class="head-actions">
                <button class="icon-act" title="创作设置" @click="openCreatorSettings" v-html="actIconSvg('gear', 15)"></button>
                <button class="icon-act" title="登录妙响" @click="startJob(api.loginAccount({ platform: 'qishui', user: '' }), '汽水登录')" v-html="actIconSvg('user', 15)"></button>
              </div>
            </div>

            <div class="creator-form">
              <div class="creator-field">
                <span>数量</span>
                <div class="stepper">
                  <button type="button" :disabled="creatorForm.count <= (creatorForm.lyric_source === 'daily' ? 0 : 1)" @click="stepCreatorField(-1)">−</button>
                  <input type="number" :min="creatorForm.lyric_source === 'daily' ? 0 : 1" :max="maxCreatorCount" v-model.number="creatorForm.count" />
                  <button type="button" :disabled="creatorForm.count >= maxCreatorCount" @click="stepCreatorField(1)">+</button>
                </div>
              </div>
              <label class="creator-field">
                <span>人声</span>
                <UiSelect v-model="creatorForm.voice" :options="creatorVoiceOptions" />
              </label>
              <label class="creator-field">
                <span>歌词来源</span>
                <UiSelect v-model="creatorForm.lyric_source" :options="creatorLyricSourceOptions" @change="onCreatorSourceChange" />
              </label>
              <label v-if="creatorForm.lyric_source !== 'daily'" class="creator-field">
                <span>主题（选择类型）</span>
                <UiSelect v-model="creatorForm.theme" :options="creatorThemeOptions" />
              </label>
              <label class="creator-field">
                <span>模式</span>
                <UiSelect v-model="creatorForm.mode" :options="creatorModeOptions" />
              </label>
              <label class="creator-field">
                <span>妙响模型
                  <button type="button" class="model-sync-btn" :disabled="creatorModelsRefreshing"
                    :title="creatorModelsRefreshing ? '正在同步官方模型' : `同步官方最新模型（当前 ${creatorModelOptions.length} 个）`"
                    @click.stop="refreshCreatorModels(true)">
                    {{ creatorModelsRefreshing ? '同步中…' : '同步模型' }}
                  </button>
                  <button v-if="creatorExhaustedModels.length" type="button" class="model-sync-btn"
                    title="清除今日模型额度标注（额度恢复后使用）" @click.stop="resetCreatorModelQuota">
                    重置额度
                  </button>
                </span>
                <UiSelect v-model="creatorForm.model" :options="creatorModelOptions"
                  :title="creatorExhaustedModels.length ? `今日额度已用完：${creatorExhaustedModels.join('、')}` : '今日额度正常的妙响模型'" />
              </label>
              <label class="creator-field">
                <span>查重</span>
                <UiSelect v-model="creatorForm.dedup" :options="creatorDedupOptions" />
              </label>
              <label class="creator-check-cell"
                :title="creatorForm.lyric_source === 'ai' && creatorForm.mode === 'direct' ? '妙响直出由妙响自行拟题写词，不经过写词预览' : ''">
                <input type="checkbox" v-model="creatorForm.preview_first"
                  :disabled="creatorForm.lyric_source === 'ai' && creatorForm.mode === 'direct'" /> 先预览选题
              </label>
            </div>

            <div class="creator-preset-row">
              <div class="creator-preset-line">
                <span class="creator-preset-label">平台</span>
                <UiSelect v-model="creatorPlatform" class="creator-platform-select" size="sm"
                  :options="dailyPlatformOptions" :title="creatorForm.lyric_source === 'daily' ? '按平台筛选定稿并独立批量生产' : '平台分类用于每日定稿，AI 写词按主题生成'" />
              </div>
              <div class="creator-preset-actions">
                <label class="creator-check-cell"
                  title="生成中当前模型今日额度用完后，自动切换到其他可用模型继续生成剩余曲目；关闭则需手动选择">
                  <input type="checkbox" v-model="creatorAutoSwitchModel" @change="saveAutoSwitchModel" /> 额度用完自动换模型
                </label>
                <span class="creator-form-note">{{ creatorFormNote }}</span>
                <button class="btn primary" :disabled="creatorSubmitting" @click="submitCreator">
                  {{ creatorSubmitting ? '提交中…' : '加入队列' }}
                </button>
              </div>
            </div>
          </section>

          <!-- 定稿曲库：与「歌曲」模块共用 daily_tracks.json 与完整制作详情弹窗 -->
          <section v-if="creatorForm.lyric_source === 'daily'" class="card creator-daily-panel">
            <div class="card-head">
              <div class="head-left">
                <span class="card-title">定稿曲库</span>
                <span class="card-meta">共 {{ creatorDailyTracks.length }} 首 · 当前筛选 {{ dailyFilteredTracks.length }} 首 · 已选 <b class="sel-count">{{ selectedDailyIds.length }}</b> 首</span>
              </div>
              <div class="head-actions">
                <button class="icon-act" :class="{ primary: allDailySelected }"
                  :title="allDailySelected ? '取消全选' : '全选当前'" :disabled="!dailyFilteredTracks.length"
                  @click="toggleSelectAllDaily" v-html="actIconSvg(allDailySelected ? 'close' : 'checkAll', 15)"></button>
                <button class="icon-act" title="刷新定稿曲库" :disabled="creatorDailyLoading" @click="loadCreatorDailyTracks" v-html="actIconSvg('refresh', 15)"></button>
                <button class="icon-act danger" title="一键删除所选定稿"
                  :disabled="!selectedDailyIds.length || creatorDailyLoading"
                  @click="askDeleteDailyTracks" v-html="actIconSvg('trash', 15)"></button>
              </div>
            </div>
            <div v-if="creatorDailyLoading || bootLoading" class="skel-daily-grid">
              <div v-for="n in 9" :key="n" class="skel skel-daily-item"></div>
            </div>
            <div v-else-if="creatorDailyTracks.length" class="creator-daily-grid">
              <div v-for="t in dailyFilteredTracks" :key="t.id"
                :class="['daily-song-card', { selected: selectedDailyIds.includes(t.id) }]"
                :title="`${t.id}《${t.title}》\n${t.type}\n${t.voice || ''}`"
                @click="toggleDailyTrack(t.id)">
                <span class="dsc-check">{{ dailySelectedIndex(t.id) }}</span>
                <div class="dsc-info">
                  <b>{{ t.title }}</b>
                  <span>{{ t.id }} · {{ t.type }}</span>
                </div>
                <em v-if="t.pure_music" class="dsc-tag">纯音乐</em>
                <button type="button" class="dsc-act" title="查看定稿歌词"
                  @click.stop="showLyric({ title: t.title, duration: t.lyrics_chars + ' 字', genre: t.type, lyric: t.lyrics })">词</button>
                <button type="button" class="dsc-act" title="查看 / 修改完整制作详情（与歌曲模块同步）"
                  @click.stop="openDailyEditById(t.id)">详情</button>
              </div>
            </div>
            <div v-else class="empty">暂未读取到每日定稿曲目</div>
            <p class="hint creator-daily-hint">点击歌曲选中/取消，选中顺序即生成顺序；点「详情」与「歌曲」模块同步编辑制作详情。</p>
          </section>

          <!-- 子进程能力自检失败：给出明确可操作的桌面启动指引 -->
          <section v-if="creatorStatus?.child_process_ok === false" class="card quota-banner child-proc-banner">
            <div class="quota-head">
              <span v-html="actIconSvg('warn', 17)"></span>
              <b>当前运行环境禁止派生子进程</b>
              <span class="quota-sub">请关闭本窗口，双击桌面「音乐生产工作台」快捷方式重新启动；否则创作/采集/上传会失败</span>
            </div>
          </section>

          <!-- 模型今日额度用完且关闭自动切换：等待用户直接选择可用模型继续 -->
          <section v-if="creatorAwaitingBatch" class="card quota-banner model-await-banner">
            <div class="quota-head">
              <span v-html="actIconSvg('warn', 17)"></span>
              <b>{{ creatorAwaitingBatch.await_model.exhausted }} 今日额度已用完 · 待选择模型</b>
              <span class="quota-sub">已导出 {{ creatorAwaitingBatch.stats?.exported || 0 }} 首，选定其他模型后在本任务内继续生成剩余曲目</span>
            </div>
            <div class="await-model-row">
              <UiSelect v-model="modelSwitchPick" :options="creatorModelOptions" placeholder="选择可用模型" />
              <button class="btn primary" :disabled="!modelSwitchPick"
                @click="applyBatchModelSwitch(creatorAwaitingBatch.id, modelSwitchPick)">用所选模型继续</button>
              <button class="btn" @click="stopCreator(creatorAwaitingBatch)">停止任务</button>
            </div>
          </section>

          <!-- 妙响平台免费额度上限提示：列出已完成与未完成曲目 -->
          <section v-if="quotaBatch" class="card quota-banner">
            <div class="quota-head">
              <span v-html="actIconSvg('warn', 17)"></span>
              <b>妙响平台免费生成次数已达上限</b>
              <span class="quota-sub">已停止后续生成，已完成歌曲已全部落盘至创作成品库</span>
            </div>
            <p v-if="quotaBatch.error" class="quota-err">{{ quotaBatch.error }}</p>
            <div class="quota-cols">
              <div>
                <b class="quota-col-title ok">已完成（{{ quotaBatch.summary?.completed?.length ?? quotaBatch.stats?.exported ?? 0 }} 首）</b>
                <div class="quota-list">{{ (quotaBatch.summary?.completed || []).join('、') || '无' }}</div>
              </div>
              <div>
                <b class="quota-col-title warn">未完成（{{ quotaBatch.summary?.incomplete?.length ?? 0 }} 首）</b>
                <div class="quota-list">{{ (quotaBatch.summary?.incomplete || []).join('、') || '无' }}</div>
              </div>
            </div>
          </section>

          <div class="creator-workspace">
            <!-- 左栏：任务队列 + 历史 -->
            <section class="card creator-side">
              <div class="card-head creator-subhead">
                <div class="head-left">
                  <span class="card-title">任务队列</span>
                  <span class="card-meta">{{ creatorBatches.length }} 单 · 进行中 {{ creatorActiveCount }} · 完成 {{ creatorDoneCount }}</span>
                </div>
                <button class="icon-act ghost" title="清空已结束任务"
                  :disabled="!creatorBatches.some(b => ['done', 'failed', 'cancelled'].includes(b.status))"
                  @click="clearCreatorFinished" v-html="actIconSvg('trash', 15)"></button>
              </div>
              <div class="creator-history-row">
                <UiSelect class="creator-history-select" v-model="creatorSelectedId" :options="creatorHistoryOptions" placeholder="选择历史任务" />
                <button class="icon-act" title="导出报告" :disabled="!creatorSelected" @click="exportCreatorReport(creatorSelected)" v-html="actIconSvg('download', 15)"></button>
              </div>

              <div class="creator-queue">
                <template v-if="creatorLoading || bootLoading">
                  <div v-for="n in 3" :key="n" class="skel-tile" style="min-height: 68px">
                    <div class="skel skel-line" style="width: 65%"></div>
                    <div class="skel skel-line" style="width: 42%"></div>
                  </div>
                </template>
                <template v-else>
                  <div v-for="(b, i) in creatorBatches" :key="b.id"
                    :class="['creator-queue-item', { active: creatorSelected?.id === b.id }]"
                    @click="creatorSelectedId = b.id">
                    <div class="creator-queue-line1">
                      <span class="creator-queue-seq">{{ String(creatorBatches.length - i).padStart(2, '0') }}</span>
                      <b class="creator-queue-title">{{ b.display }}</b>
                      <span class="job-status" :class="creatorStatusClass(b.status)">{{ b.status_label }}</span>
                    </div>
                    <div class="creator-queue-line2">
                      <span>{{ b.source_label || (b.mode_label + ' · ' + b.config?.count + ' 首') }} · {{ b.config?.preview_first ? '先预览' : '直接生成' }}</span>
                      <span class="creator-queue-count">{{ b.stats?.exported ?? 0 }}/{{ b.stats?.total ?? 0 }}</span>
                      <button v-if="['failed', 'done'].includes(b.status) && (b.stats?.total ?? 0) > (b.stats?.exported ?? 0)"
                        class="icon-act primary" title="重试任务（复用原批次）" :disabled="creatorActiveCount > 0"
                        @click.stop="retryCreator(b)" v-html="actIconSvg('play', 14)"></button>
                      <button class="icon-act" title="移除任务" :disabled="['running', 'paused', 'preview'].includes(b.status)" @click.stop="removeCreator(b)" v-html="actIconSvg('trash', 14)"></button>
                    </div>
                    <div class="creator-queue-bar"><i :style="{ width: (b.percent ?? 0) + '%' }"></i></div>
                  </div>
                  <div v-if="!creatorBatches.length" class="empty">还没有创作任务，选好方案后点「加入队列」</div>
                </template>
              </div>

              <div class="creator-totals">
                <div><span>累计任务</span><b>{{ creatorBatches.length }}</b></div>
                <div><span>已导出歌曲</span><b>{{ creatorTotalExported }}</b></div>
                <div><span>失败歌曲</span><b :class="{ bad: creatorTotalFailed > 0 }">{{ creatorTotalFailed }}</b></div>
              </div>
            </section>

            <!-- 右栏：当前任务详情 -->
            <section v-if="creatorSelected" class="card creator-main">
              <div class="creator-detail-head">
                <div class="head-left">
                  <span class="job-status" :class="creatorStatusClass(creatorSelected.status)">{{ creatorSelected.status_label }}</span>
                  <b class="creator-detail-title">{{ creatorSelected.display }}</b>
                  <span class="creator-detail-meta">{{ creatorSelected.source_label ? creatorSelected.source_label + ' · ' : '' }}{{ creatorSelected.mode_label }} · {{ creatorSelected.active_model || creatorSelected.config?.model }} · 查重{{ creatorDedupLabel }}<template v-if="creatorSelected.model_switches?.length"> · 已换模型 {{ creatorSelected.model_switches.length }} 次</template></span>
                </div>
                <div class="creator-detail-right">
                  <span>{{ creatorSelected.stats?.exported ?? 0 }} / {{ creatorSelected.stats?.total ?? 0 }} 首</span>
                  <b>{{ creatorSelected.percent ?? 0 }}%</b>
                </div>
              </div>
              <div class="creator-main-scroll">
              <div class="creator-progress"><i :style="{ width: (creatorSelected.percent ?? 0) + '%' }"></i></div>

              <div class="creator-live">
                <div class="creator-steps-inline">
                  <span v-for="n in [1, 2, 3, 4]" :key="n" :class="['cstep', creatorStepClass(creatorSelected, n)]">
                    <i>{{ n }}</i>
                    <span>{{ ['规划与写词', '妙响生成', '自动导出', '完成'][n - 1] }}</span>
                    <em>{{ creatorStepText(creatorSelected, n) }}</em>
                  </span>
                </div>
                <div class="creator-controls">
                  <button v-if="['failed', 'done'].includes(creatorSelected.status) && (creatorSelected.stats?.total ?? 0) > (creatorSelected.stats?.exported ?? 0)"
                    class="btn primary retry-batch-btn" title="复用原批次一键重试，保留已写歌词与已导出曲目"
                    :disabled="creatorActiveCount > 0" @click="retryCreator(creatorSelected)">重试任务</button>
                  <button v-if="creatorSelected.status === 'running' && !creatorSelected.pause_requested" class="icon-act" title="暂停（当前这首导出后停住）" @click="pauseCreator(creatorSelected)" v-html="actIconSvg('pause', 15)"></button>
                  <button v-if="creatorSelected.status === 'running' && creatorSelected.pause_requested" class="icon-act" title="暂停中 · 点此取消暂停" @click="resumeCreator(creatorSelected)" v-html="actIconSvg('play', 15)"></button>
                  <button v-if="creatorSelected.status === 'paused'" class="icon-act primary" title="继续" @click="resumeCreator(creatorSelected)" v-html="actIconSvg('play', 15)"></button>
                  <button v-if="creatorSelected.status === 'preview'" class="icon-act primary" title="确认开始生成" @click="confirmCreator(creatorSelected)" v-html="actIconSvg('check', 15)"></button>
                  <button v-if="['running', 'paused', 'preview', 'queued'].includes(creatorSelected.status)" class="icon-act danger"
                    :title="creatorSelected.status === 'preview' ? '取消' : '停止'" @click="stopCreator(creatorSelected)"
                    v-html="actIconSvg(creatorSelected.status === 'preview' ? 'close' : 'stop', 15)"></button>
                </div>
              </div>

              <div class="creator-stat-strip">
                <div><span>总数</span><b>{{ creatorSelected.stats?.total ?? 0 }}</b></div>
                <div><span>写词完成</span><b>{{ creatorSelected.stats?.planned ?? 0 }}</b></div>
                <div><span>在制</span><b>{{ creatorSelected.stats?.in_flight ?? 0 }}</b></div>
                <div><span>已导出</span><b>{{ creatorSelected.stats?.exported ?? 0 }}</b></div>
                <div><span>失败</span><b :class="{ bad: (creatorSelected.stats?.failed ?? 0) > 0 }">{{ creatorSelected.stats?.failed ?? 0 }}</b></div>
                <div><span>已用时</span><b>{{ formatElapsed(creatorSelected.stats?.elapsed) }}</b></div>
                <div><span>创建时间</span><b class="time">{{ (creatorSelected.created_at || '').slice(5, 16) }}</b></div>
              </div>

              <p v-if="creatorSelected.status === 'preview'" class="hint creator-preview-hint">
                选题预览已就绪：可点「编辑」改歌名与歌词，确认无误后点「确认开始生成」进入妙响生成。
              </p>
              <div v-if="creatorSelected.error" class="job-error">{{ creatorSelected.error }}</div>

              <div class="creator-section-label">曲目 <span>{{ creatorSelected.tracks?.length || 0 }}</span></div>
              <div class="creator-track-table">
                <div class="creator-track-head">
                  <span>#</span><span>歌名 / 类型</span><span>状态</span><span>时长</span><span>操作</span>
                </div>
                <div v-for="tr in (creatorSelected.tracks || [])" :key="tr.index" class="creator-track-row">
                  <span class="tr-id">{{ tr.id }}</span>
                  <div class="tr-info">
                    <b>{{ tr.title || (tr.status === 'planning' ? '正在写词…' : tr.status === 'pending' ? '待规划' : '（待拟题）') }}</b>
                    <span v-if="tr.type" :title="tr.type">{{ tr.type }}</span>
                    <em v-if="tr.error" class="tr-error">{{ tr.error }}</em>
                  </div>
                  <span class="tr-state" :class="tr.status">{{ tr.status_label || tr.status }}</span>
                  <span class="tr-dur">{{ tr.duration || '—' }}</span>
                  <div class="tr-actions">
                    <button v-if="tr.status === 'exported' && tr.audio_url" class="icon-act"
                      :class="{ primary: isTrackPlaying(tr) }" :title="isTrackPlaying(tr) ? '暂停' : '播放'"
                      @click="toggleCreatorTrack(creatorSelected, tr)"
                      v-html="actIconSvg(isTrackPlaying(tr) ? 'pause' : 'play', 14)"></button>
                    <button v-if="tr.lyrics" class="icon-act" title="查看歌词"
                      @click="showLyric({ title: tr.title, duration: tr.duration || '', genre: tr.type || '', lyric: tr.lyrics })"
                      v-html="actIconSvg('eye', 14)"></button>
                    <button v-if="creatorSelected.status === 'preview' && tr.status !== 'failed'" class="icon-act" title="编辑曲目"
                      @click="openTrackEdit(creatorSelected, tr)" v-html="actIconSvg('edit', 14)"></button>
                  </div>
                </div>
                <div v-if="!creatorSelected.tracks?.length" class="empty">暂无曲目</div>
              </div>

              <template v-if="creatorExportedTracks.length">
                <div class="creator-section-label">成品 <span>{{ creatorExportedTracks.length }}</span></div>
                <div class="creator-export-grid">
                  <div v-for="tr in creatorExportedTracks" :key="tr.index" class="creator-export-card">
                    <div class="ce-cover" :title="isTrackPlaying(tr) ? '暂停' : '播放'"
                      @click="toggleCreatorTrack(creatorSelected, tr)">
                      <img v-if="tr.cover_url" :src="tr.cover_url" :alt="tr.title" loading="lazy" />
                      <span v-else>无封面</span>
                      <i class="ce-play" v-html="actIconSvg(isTrackPlaying(tr) ? 'pause' : 'play', 15)"></i>
                    </div>
                    <div class="ce-info">
                      <b>{{ tr.title }}</b>
                      <span>{{ tr.duration || '—' }} · {{ tr.type || creatorSelected.config?.theme }}</span>
                    </div>
                    <div class="ce-actions">
                      <button class="icon-act" :class="{ primary: isTrackPlaying(tr) }"
                        :title="isTrackPlaying(tr) ? '暂停' : '播放'" @click="toggleCreatorTrack(creatorSelected, tr)"
                        v-html="actIconSvg(isTrackPlaying(tr) ? 'pause' : 'play', 14)"></button>
                      <button class="icon-act" title="查看歌词"
                        @click="showLyric({ title: tr.title, duration: tr.duration || '', genre: tr.type || '', lyric: tr.lyrics })"
                        v-html="actIconSvg('eye', 14)"></button>
                    </div>
                  </div>
                </div>
              </template>

              <details v-if="creatorSelected.logs_tail?.length" class="creator-logs">
                <summary>运行日志（末尾 {{ creatorSelected.logs_tail.length }} 行）</summary>
                <pre class="logbox">{{ creatorSelected.logs_tail.join('\n') }}</pre>
              </details>
              </div>
            </section>
            <section v-else class="card creator-main creator-empty">
              <div class="creator-empty-title">还没有创作任务</div>
              <ol class="creator-empty-steps">
                <li><b>选来源与主题</b><span>每日定稿直接取用 {{ creatorOptions?.daily_total ?? 40 }} 首定稿提示词；AI 写词按主题逐首策划并规避历史歌名。</span></li>
                <li><b>预览与修改</b><span>勾选「先预览选题」后，可逐首查看并编辑歌名与歌词，再确认开始妙响生成。</span></li>
                <li><b>自动生成导出</b><span>妙响生成完成后自动下载音频、封面、歌词，并生成批次报告。</span></li>
              </ol>
              <div class="creator-empty-tips">
                <span>当前定稿 {{ creatorOptions?.daily_total ?? 0 }} 首</span>
                <span>妙响模型 {{ creatorForm.model }}</span>
                <span>AI API {{ aiApiLabel }}</span>
                <span>妙响{{ creatorStatus?.qishui?.logged_in ? '已登录' : '未登录' }}</span>
              </div>
            </section>
          </div>

          <!-- 创作成品库：全部批次已导出歌曲，点击封面打开右侧完整播放器 -->
          <section v-if="creatorLibraryTracks.length" class="card creator-library">
            <div class="card-head creator-subhead">
              <div class="head-left">
                <span class="card-title">创作成品库</span>
                <span class="card-meta">共 {{ creatorLibraryTracks.length }} 首 · 点击歌曲在右侧打开完整播放器</span>
              </div>
            </div>
            <div class="creator-library-grid">
              <div v-for="(tr, idx) in creatorLibraryTracks" :key="tr.batchId + '_' + tr.index"
                :class="['lib-song-card', { playing: playingUrl === tr.audio_url && player.open }]"
                @click="playLibraryTrack(idx)">
                <div class="lsc-cover">
                  <img v-if="tr.cover_url" :src="tr.cover_url" :alt="tr.title" loading="lazy" />
                  <span v-else>无封面</span>
                  <i class="lsc-play" v-html="actIconSvg(isTrackPlaying(tr) ? 'pause' : 'play', 15)"></i>
                </div>
                <div class="lsc-info">
                  <b>{{ tr.title }}</b>
                  <span>{{ tr.duration || '—' }} · {{ tr.batchDate }} · {{ tr.type || tr.batchTheme }}</span>
                </div>
                <button class="icon-act danger lsc-del" title="删除这首成品（同步作品库）"
                  @click.stop="askDeleteCreatorSong(tr)" v-html="actIconSvg('trash', 14)"></button>
              </div>
            </div>
          </section>
        </template>

        <!-- ============ 数据采集：按用户 + 平台 ============ -->
        <template v-else-if="currentView === 'collector'">
          <div v-if="!collectorDirReady" class="collector-warn">
            内部采集平台数据目录缺失，当前为明确空态，不会加载包内样例数据；请检查数据目录后刷新。
          </div>
          <section class="card">
            <div class="card-head">
              <span class="card-title">抓取作品指数</span>
              <div class="head-actions">
                <UiSelect v-model="collectPlatform" class="head-select" :options="collectPlatformOptions" placeholder="全部平台" title="选择采集平台" />
              </div>
            </div>
            <div class="login-status-bar">
              <span class="login-status-label">已登录</span>
              <span v-for="b in loggedInBadges" :key="b.key" class="login-badge"><b>{{ b.label }}</b><em>{{ b.name }}</em></span>
              <span v-if="!loggedInBadges.length" class="login-none">尚未登录，请前往【设置】登录</span>
              <span v-else-if="!collectorHasAccount" class="login-none">所选平台尚未登录，请前往【设置】登录</span>
              <button v-if="!collectorHasAccount" class="btn tiny primary login-go" @click="onViewChange('settings')">前往设置</button>
            </div>
            <div class="row">
              <label>用户</label>
              <UiSelect v-model="collectUser" :options="collectUserOptions" placeholder="全部用户" />
              <button class="btn primary" @click="startCollect">开始抓取</button>
            </div>
            <p class="hint">{{ collectHint }}</p>
            <div class="cap-strip">
              <span v-for="info in platformInfo" :key="info.id" class="cap-pill"
                :class="{ off: info.capabilities?.supports_fetch === false, on: info.logged_in }"
                :title="info.reason || `${info.label}：${info.logged_in ? '已登录' : '未登录'}`">
                <b>{{ info.label }}</b>
                <em>{{ info.capabilities?.supports_fetch === false ? '采集未接入' : (info.logged_in ? '已登录' : '未登录') }}</em>
                <i v-if="info.last_fetch">最近 {{ info.last_fetch }}</i>
                <small v-if="info.reason" class="cap-reason">{{ info.reason }}</small>
              </span>
            </div>
            <div v-if="latestCollectorResults.length" class="collector-results">
              <span class="collector-results-title">逐平台结果</span>
              <span v-for="pr in latestCollectorResults" :key="pr.platform"
                class="result-pill" :class="pr.ok ? 'ok' : 'fail'"
                :title="pr.stderr || pr.stdout || (pr.ok ? '采集成功' : '采集失败')">
                <b>{{ pr.label }}</b> {{ pr.ok ? '成功' : '失败' }}<em v-if="pr.stderr">：{{ pr.stderr }}</em>
              </span>
            </div>
          </section>
          <section class="card">
            <div class="card-head">
              <span class="card-title">最近报表</span>
              <div class="head-actions">
                <button class="btn tiny" @click="openFieldMeta('all')">字段释义</button>
                <UiSelect v-model="reportPlatform" class="head-select" :options="reportPlatformOptions" placeholder="全部平台" title="选择报表平台" />
              </div>
            </div>
            <div v-if="reportNotices.length" class="report-notices">
              <span v-for="n in reportNotices" :key="n.id" class="report-notice" :class="n.level">{{ n.text }}</span>
            </div>
            <div v-for="group in reportGroups" :key="group.platform" class="report-group">
              <div class="report-group-head">
                <b>{{ group.label }}</b>
                <span v-if="group.updated_at" class="report-group-time">最近 {{ group.updated_at }}</span>
                <button class="btn tiny" @click="openFieldMeta(group.platform)">字段释义</button>
              </div>
              <div v-if="group.reason" class="report-group-reason" :title="group.reason">{{ group.reason }}</div>
              <div class="table-scroll">
                <table class="table">
                  <thead><tr>
                    <th v-for="(col, ci) in group.columns" :key="col"
                      :class="{ 'sorted-col': reportSort.group === group.platform && reportSort.column === col }">
                      <button type="button" class="th-sort" @click="toggleReportSort(group.platform, col)"
                        :title="'点击按「' + col + '」排序'">{{ col }}<span v-if="reportSort.group === group.platform && reportSort.column === col">{{ reportSort.desc ? ' ▼' : ' ▲' }}</span></button>
                      <button type="button" class="meta-help"
                        :title="(group.field_meta?.[ci]?.desc || col) + (group.field_meta?.[ci]?.note ? '；' + group.field_meta[ci].note : '')"
                        @click="openFieldMeta(group.platform, col)">?</button>
                    </th>
                  </tr></thead>
                  <tbody>
                    <tr v-for="(r, idx) in groupDisplayRows(group)" :key="idx">
                      <td v-for="col in group.columns" :key="col">{{ formatMetricCell(r[col]) }}</td>
                    </tr>
                    <tr v-if="bootLoading"><td :colspan="Math.max(1, group.columns.length)"><div class="skel-list">
                      <div v-for="n in 4" :key="n" class="skel-table-row">
                        <div class="skel skel-line" style="width: 22%"></div>
                        <div class="skel skel-line" style="width: 16%"></div>
                        <div class="skel skel-line" style="width: 16%"></div>
                        <div class="skel skel-line" style="width: 16%"></div>
                      </div>
                    </div></td></tr>
                    <tr v-else-if="!group.rows?.length"><td :colspan="Math.max(1, group.columns.length)" class="empty">暂无采集数据</td></tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div v-if="!reportGroups.length" class="table-scroll">
              <table class="table">
                <thead><tr><th v-for="col in reportColumns" :key="col">{{ col }}</th></tr></thead>
                <tbody>
                  <tr v-for="(r, idx) in [...report].reverse().slice(0, 12)" :key="idx">
                    <td v-for="col in reportColumns" :key="col">{{ formatMetricCell(r[col]) }}</td>
                  </tr>
                  <tr v-if="!report.length"><td :colspan="Math.max(1, reportColumns.length)" class="empty">暂无数据</td></tr>
                </tbody>
              </table>
            </div>
          </section>
        </template>

        <!-- ============ 定稿：查看、修改与自定义设置 ============ -->
        <template v-else-if="currentView === 'pipeline'">
          <section class="card">
            <div class="card-head">
              <span class="card-title">定稿</span>
              <div class="head-actions">
                <span class="card-meta">共 {{ dailyTracks.length }} 首 · 每日 {{ dailySettings.每日数量 }} 首</span>
                <button class="icon-act" title="刷新定稿" :disabled="dailyLoading" @click="loadDailyTracks" v-html="actIconSvg('refresh', 15)"></button>
                <button class="icon-act" title="校验定稿" @click="startJob(api.pipelineRun('daily', ['--expected', String(dailyTracks.length || 50)]), '校验任务')" v-html="actIconSvg('check', 15)"></button>
              </div>
            </div>

            <div class="daily-settings-bar">
              <div class="daily-count-cell" :title="dailyPlatformFilter === 'all' ? '调整全部平台每日定稿数量' : `调整${dailyPlatformShort(dailyPlatformFilter)}的每日定稿数量`">
                <span>每日数量</span>
                <div class="stepper">
                  <button type="button" :disabled="dailySettingsSaving || dailySettings.每日数量 <= (dailyPlatformFilter === 'all' ? 1 : 0)" @click="stepDailyCount(-1)">−</button>
                  <input type="number" min="0" max="100" :value="dailySettings.每日数量"
                    @change="e => saveDailySettings({ 每日数量: Number(e.target.value) })" />
                  <button type="button" :disabled="dailySettingsSaving || dailySettings.每日数量 >= 100" @click="stepDailyCount(1)">+</button>
                </div>
              </div>
              <label class="daily-check-cell">
                <input type="checkbox" :checked="dailySettings.随机戏腔" @change="e => saveDailySettings({ 随机戏腔: e.target.checked })" /> 随机戏腔
              </label>
              <button class="btn tiny" :class="{ active: dailyCustomOpen }" @click="dailyCustomOpen = !dailyCustomOpen">
                {{ dailyCustomOpen ? '收起自定义设置' : '自定义设置' }}
              </button>
              <div class="daily-platform-cell">
                <span>平台</span>
                <UiSelect v-model="dailyPlatformFilter" class="daily-platform-select" size="sm"
                  :options="dailyPlatformOptions" title="按平台筛选定稿" />
              </div>
              <button class="btn tiny" :disabled="dailyClassifying" title="仅补齐未分类曲目，不改动已有分类"
                @click="classifyDailyTracksNow">
                {{ dailyClassifying ? '分类中…' : '按规则分类' }}
              </button>
            </div>

            <div v-if="dailyCustomOpen" class="daily-custom-panel">
              <label class="daily-label">生成站点
                <input v-model="dailySettings.站点" placeholder="https://music.douyin.com/studio/create" />
              </label>
              <label class="daily-label">音色增强（顶层总纲，随每首提示词写入）
                <textarea v-model="dailySettings.音色增强" rows="5" placeholder="全局音色、混音与母带口径…"></textarea>
              </label>
              <div class="daily-custom-foot">
                <button class="btn tiny primary" :disabled="dailySettingsSaving" @click="saveDailySettings()">
                  {{ dailySettingsSaving ? '保存中…' : '保存自定义设置' }}
                </button>
              </div>
            </div>

            <div class="song-list">
              <template v-if="dailyLoading || bootLoading">
                <div v-for="n in 6" :key="n" class="skel-row">
                  <div class="skel skel-line" style="width: 24px; height: 14px; flex-shrink: 0"></div>
                  <div class="skel-row-body">
                    <div class="skel skel-line" style="width: 26%"></div>
                    <div class="skel skel-line" style="width: 18%"></div>
                    <div class="skel skel-line" style="width: 38%"></div>
                  </div>
                  <div class="skel-row-actions"><div class="skel skel-pill" style="width: 84px"></div></div>
                </div>
              </template>
              <template v-else>
                <div v-for="t in dailyVisibleTracks" :key="t.id" class="song-row daily-row">
                  <span class="daily-seq">{{ String(dailySeq(t)).padStart(2, '0') }}</span>
                  <div class="song-info">
                    <div class="song-title">{{ t.标题 || '（未命名）' }}<span class="daily-plat-badge" :class="dailyPlatformClass(t.平台)" :title="t.平台依据 || '未分类'">{{ dailyPlatformShort(t.平台) }}</span></div>
                  <div class="song-meta">{{ t.id }} · {{ t.类型 }} · 歌词 {{ t.歌词字数 || 0 }} 字</div>
                  <div class="song-genre" :title="t.音色">{{ t.音色 }}</div>
                </div>
                <div class="song-actions">
                  <button class="btn tiny" title="查看 / 修改定稿制作详情" @click="openDailyEdit(t)">词</button>
                </div>
                </div>
                <div v-if="!dailyVisibleTracks.length" class="empty">{{ dailyTracks.length ? '该平台暂无曲目' : '暂无每日曲目' }}</div>
              </template>
            </div>
          </section>
        </template>

        <!-- ============ 批量上传 ============ -->
        <template v-else-if="currentView === 'uploader'">
          <!-- 设置合卡：素材目录 + 上传设置 + 操作 -->
          <section class="card">
            <div class="card-head upload-card-head">
              <span class="card-title">批量上传设置</span>
              <div class="head-actions">
                <div class="cap-strip">
                  <span v-for="info in uploaderPlatforms" :key="info.id" class="cap-pill"
                    :class="{ off: !info.capabilities?.supports_background && info.id !== 'fanqie' }"
                    :title="info.reason || `${info.label}上传能力`">
                    <b>{{ info.label }}</b>
                    <em>{{ info.reason || '上传已接入' }}</em>
                  </span>
                </div>
                <UiSelect v-model="uploadPlatform" class="head-select" :options="uploadPlatformOptions" placeholder="番茄" title="选择上传平台" />
              </div>
            </div>
            <div class="login-status-bar">
              <span class="login-status-label">已登录</span>
              <span v-for="b in loggedInBadges" :key="b.key" class="login-badge"><b>{{ b.label }}</b><em>{{ b.name }}</em></span>
              <span v-if="!loggedInBadges.length" class="login-none">尚未登录，请前往【设置】登录</span>
              <span v-else-if="!uploaderHasAccount" class="login-none">所选平台尚未登录，请前往【设置】登录</span>
              <button v-if="!uploaderHasAccount" class="btn tiny primary login-go" @click="onViewChange('settings')">前往设置</button>
            </div>
            <section v-if="canReconnectUpload" class="card quota-banner upload-reconnect-banner">
              <div class="quota-head">
                <span v-html="actIconSvg('warn', 17)"></span>
                <b>检测到上次上传任务仍在运行/浏览器仍打开（已同步 {{ uploaderSession.done }}/{{ uploaderSession.total }} 首）</b>
                <button class="btn primary" @click="reconnectUpload">重新连接任务</button>
              </div>
              <p v-if="uploaderSession.message" class="quota-sub">{{ uploaderSession.message }}</p>
            </section>
            <div class="upload-form">
              <div class="upload-row">
                <label class="upload-label">素材目录</label>
                <UiSelect v-model="selectedFolder" :options="folderOptions" placeholder="选择导出批次" />
                <button class="btn" :disabled="uploadRunning || folderPickerBusy" title="选择本地歌曲文件夹继续上传"
                  @click="pickUploadFolder">
                  <span v-html="actIconSvg('folder', 14)" style="display:inline-grid;vertical-align:-2px;margin-right:6px"></span>{{ folderPickerBusy ? '选择中…' : '选择文件夹' }}
                </button>
                <button class="btn" :disabled="uploadSongsLoading" @click="listUploadSongs">
                  <span v-html="actIconSvg('list', 14)" style="display:inline-grid;vertical-align:-2px;margin-right:6px"></span>{{ uploadSongsLoading ? '读取中…' : '列出歌曲' }}
                </button>
              </div>
              <div class="upload-row">
                <label class="upload-label">模式</label>
                <UiSelect v-model="uploadMode" :options="uploadModeOptions" />
                <template v-if="uploadMode === 'test'">
                  <label class="upload-sub">数量</label>
                  <input type="number" v-model.number="testCount" min="1" />
                </template>
                <label class="upload-sub" title="从第几首开始上传，用于断点继续">起始</label>
                <input type="number" v-model.number="uploadStartSeq" min="1" title="从第几首开始上传" :disabled="uploadRunning" />
              </div>
              <div v-if="uploaderCaps.supports_next_step !== false" class="upload-row">
                <label class="check"><input type="checkbox" v-model="confirmNext" /> 填完自动点“下一步”提交</label>
                <span class="tip-wrap" tabindex="0">
                  <span class="tip-icon">!</span>
                  <span class="tip-box">默认只填表、不提交，浏览器保持打开供人工核对。自动提交需勾选确认，测试模式强制忽略；「挂起」不终止进程，当前这首填完后停在下一首前，点「继续」从断点接着跑。</span>
                </span>
              </div>
              <div v-else class="upload-row">
                <label class="check"><input type="checkbox" checked disabled /> 腾讯上传只填表、不点「下一步」/提交</label>
                <button class="btn tiny" :class="{ active: tencentSettingsOpen }" @click="openTencentSettings">
                  {{ tencentSettingsOpen ? '收起腾讯设置' : '腾讯上传设置' }}
                </button>
              </div>
            </div>
            <div v-if="uploadPlatform === 'tencent' && tencentSettingsOpen" class="tencent-cfg-panel">
              <div class="tencent-cfg-grid">
                <label>专辑名称<input v-model="tencentForm.album_name" placeholder="留空由平台自动生成" /></label>
                <label>专辑类型<input v-model="tencentForm.album_type" placeholder="EP/Single" /></label>
                <label>专辑流派<input v-model="tencentForm.album_genre" placeholder="流行" /></label>
                <label>专辑语种
                  <UiSelect v-model="tencentForm.album_language" :options="[{ value: 'auto', label: '按歌曲自动' }, { value: '国语', label: '国语' }, { value: '粤语', label: '粤语' }, { value: '英语', label: '英语' }]" />
                </label>
                <label>歌曲语种
                  <UiSelect v-model="tencentForm.song_language" :options="[{ value: 'auto', label: '按歌词自动' }, { value: '国语', label: '国语' }, { value: '粤语', label: '粤语' }, { value: '英语', label: '英语' }]" />
                </label>
                <label>歌曲流派<input v-model="tencentForm.song_genre" placeholder="流行" /></label>
                <label>歌曲版本<input v-model="tencentForm.song_version" placeholder="完整版" /></label>
                <label>AI 生成工具<input v-model="tencentForm.ai_tool" placeholder="汽水妙响" /></label>
                <label>测试首数<input type="number" v-model.number="tencentForm.test_count" min="0" /></label>
              </div>
              <div class="tencent-cfg-checks">
                <label class="check"><input type="checkbox" v-model="tencentForm.ai_music" /> 声明为 AI 音乐（默认「是」）</label>
                <label class="check"><input type="checkbox" v-model="tencentForm.delete_sensitive" /> 敏感词自动删除该歌曲</label>
                <button class="btn primary tiny" :disabled="tencentSettingsSaving" @click="saveTencentSettings">{{ tencentSettingsSaving ? '保存中…' : '保存设置' }}</button>
              </div>
              <p class="hint">配置写入 <code>data/uploader/tencent/config.json</code>；腾讯上传与采集/登录共用内部 profile，绝不复制系统浏览器登录态。</p>
            </div>
            <div class="upload-row upload-actions">
              <button class="btn primary" :disabled="uploadRunning || !uploaderSupported" @click="startUpload">开始上传</button>
              <button class="btn" title="挂起（当前这首填完后暂停）" :disabled="!uploadRunning || uploadPaused" @click="pauseUpload">
                <span v-html="actIconSvg('pause', 15)" style="display:inline-grid;vertical-align:-2px;margin-right:6px"></span>挂起
              </button>
              <button v-if="uploadPaused" class="btn primary" title="继续上传" @click="resumeUpload">
                <span v-html="actIconSvg('play', 15)" style="display:inline-grid;vertical-align:-2px;margin-right:6px"></span>继续上传
              </button>
              <button v-if="uploadRunning" class="btn danger" title="停止上传" @click="stopUpload">
                <span v-html="actIconSvg('stop', 15)" style="display:inline-grid;vertical-align:-2px;margin-right:6px"></span>停止
              </button>
              <button v-if="uploadFillDone" class="icon-act" title="弹出浏览器核对" @click="showUploadBrowser" v-html="actIconSvg('window', 15)"></button>
              <button v-if="uploadFillDone" class="icon-act" title="关闭上传浏览器" @click="closeUploadBrowser" v-html="actIconSvg('close', 15)"></button>
            </div>
          </section>

          <!-- 下方左右等高双卡：点击开始上传自动展开 -->
          <div v-if="uploadPanelOpen" ref="progressPanelEl" class="upload-duo">
            <!-- 左卡：上传进度 + 逐首状态（占满下方空白，内部滚动） -->
            <section class="card duo-card">
              <div class="card-head">
                <span class="card-title">上传进度</span>
                <span class="job-status" :class="uploadFillDone ? 'succeeded' : (uploadPaused ? 'paused' : uploadProgress.status)">{{ uploadFillDone ? '已填完' : (uploadPaused ? '已挂起' : uploadProgress.status === 'idle' ? '待运行' : jobStatusLabel(uploadProgress.status)) }}</span>
              </div>
              <div class="duo-body">
                <div class="progress-body">
                  <div class="progress-current">
                    <template v-if="uploadFillDone">已全部填完，请到浏览器核对后点「下一步」提交</template>
                    <template v-else-if="uploadProgress.currentTitle">
                      {{ uploadPaused ? (uploadProgress.done >= uploadProgress.currentSeq ? '已挂起（下一首开始前暂停）：' : '已挂起（当前这首填完后暂停）：') : '正在上传：' }}第 {{ uploadProgress.currentSeq }} 首《{{ uploadProgress.currentTitle }}》
                    </template>
                    <template v-else>{{ uploadProgress.status === 'idle' ? '点击「开始上传」后实时显示当前曲目' : uploadPaused ? '已挂起，等待继续…' : '正在准备浏览器与登录态…' }}</template>
                  </div>
                  <div class="progress-bar">
                    <div class="progress-fill" :style="{ width: (uploadProgress.total ? Math.min(100, uploadProgress.done / uploadProgress.total * 100) : 0) + '%' }"></div>
                  </div>
                  <div class="progress-meta">已完成 {{ uploadProgress.done }} / {{ uploadProgress.total || uploadSongs.length || '—' }} 首</div>
                  <div v-if="uploadProgress.message" class="job-error">{{ uploadProgress.message }}</div>
                </div>
                <div class="track-head">逐首状态</div>
                <div class="upload-track-list">
                  <div v-for="s in uploadTrack" :key="s.seq" :class="['upload-track-item', s.state]">
                    <span class="upload-song-seq">{{ String(s.seq).padStart(2, '0') }}</span>
                    <span class="upload-song-title">{{ s.title || '—' }}</span>
                    <span class="track-state">
                      {{ s.state === 'doing' ? (uploadPaused ? '已挂起' : '上传中') : s.state === 'done' ? '上传完成' : s.state === 'deleted' ? '敏感词删除' : s.state === 'failed' ? '失败' : '等待中' }}
                    </span>
                  </div>
                  <template v-if="uploadSongsLoading">
                    <div v-for="n in 5" :key="n" class="skel-table-row">
                      <div class="skel skel-line" style="width: 24px; flex-shrink: 0"></div>
                      <div class="skel skel-line" style="width: 52%"></div>
                      <div class="skel skel-line" style="width: 44px; margin-left: auto"></div>
                    </div>
                  </template>
                  <div v-else-if="!uploadTrack.length" class="empty">点击「列出歌曲」或「开始上传」后显示逐首状态</div>
                </div>
              </div>
            </section>

            <!-- 右卡：按顺序列出歌曲名 -->
            <section class="card duo-card">
              <div class="card-head">
                <span class="card-title">歌曲顺序</span>
                <span class="card-meta">共 {{ uploadSongs.length }} 首</span>
              </div>
              <div class="duo-body">
                <div class="upload-song-list">
                  <div v-for="s in uploadSongs" :key="s.seq"
                    :class="['upload-song-item', { doing: s.seq === uploadProgress.currentSeq && uploadProgress.status === 'running', done: s.seq <= uploadProgress.done }]">
                    <span class="upload-song-seq">{{ String(s.seq).padStart(2, '0') }}</span>
                    <span class="upload-song-title">{{ s.title }}</span>
                  </div>
                  <template v-if="uploadSongsLoading">
                    <div v-for="n in 6" :key="n" class="skel-table-row">
                      <div class="skel skel-line" style="width: 24px; flex-shrink: 0"></div>
                      <div class="skel skel-line" style="width: 60%"></div>
                    </div>
                  </template>
                  <div v-else-if="!uploadSongs.length" class="empty">点击「列出歌曲」按顺序展示歌名</div>
                </div>
              </div>
            </section>
          </div>
        </template>

        <!-- ============ 任务中心：成功/失败均保留 30 天，仅可查看日志 ============ -->
        <template v-else-if="currentView === 'jobs'">
          <section class="card">
            <div class="card-head">
              <span class="card-title">任务列表</span>
              <span class="card-meta">共 {{ jobs.length }} 条 · 成功/失败均保留 30 天</span>
            </div>
            <div class="job-list">
              <div v-for="j in jobs" :key="j.id" class="job-item">
                <div class="job-main">
                  <span class="job-status" :class="j.status === 'canceled' ? 'cancelled' : j.status">{{ jobStatusLabel(j.status) }}</span>
                  <b>{{ jobLabel(j) }}</b>
                  <div class="job-actions">
                    <button class="icon-act" title="查看运行日志" @click="viewJobLogs(j.id)" v-html="actIconSvg('log', 14)"></button>
                    <button v-if="j.status==='running'||j.status==='queued'" class="icon-act danger" title="取消任务" @click="cancelJob(j.id)" v-html="actIconSvg('close', 14)"></button>
                  </div>
                  <span class="job-time">{{ j.created_at }}</span>
                </div>
                <div v-if="j.error" class="job-error">{{ j.error }}</div>
              </div>
              <template v-if="bootLoading">
                <div v-for="n in 4" :key="n" class="job-item">
                  <div class="job-main" style="flex: 1">
                    <div class="skel skel-pill" style="width: 60px"></div>
                    <div class="skel skel-line" style="width: 32%"></div>
                    <div class="skel skel-line" style="width: 110px; margin-left: auto"></div>
                  </div>
                </div>
              </template>
              <div v-else-if="!jobs.length" class="empty">暂无任务</div>
            </div>
          </section>
        </template>

        <!-- ============ 设置 ============ -->
        <template v-else-if="currentView === 'settings'">
          <section class="card">
            <div class="card-head">
              <span class="card-title">平台账号</span>
              <div class="head-actions">
                <button class="icon-act" title="刷新登录态" @click="detectAccounts" v-html="actIconSvg('refresh', 15)"></button>
                <button class="btn tiny" @click="openAccountModal">登录</button>
              </div>
            </div>
            <div v-if="accountsLoading || bootLoading" class="account-grid">
              <div v-for="n in 4" :key="n" class="skel-tile">
                <div class="skel skel-line" style="width: 38%"></div>
                <div class="skel skel-line" style="width: 62%; height: 16px"></div>
              </div>
            </div>
            <div v-else class="account-grid">
              <div v-for="p in accountPlatforms" :key="p.id" class="account-tile">
                <div class="account-plat">{{ p.label }}</div>
                <div class="account-names">
                  <span v-for="a in accounts.filter(x => x.platform === p.id)" :key="a.id" class="account-name">{{ a.name }}</span>
                  <span v-if="!accounts.some(x => x.platform === p.id)" class="account-none">未登录</span>
                </div>
              </div>
            </div>
          </section>

          <section class="card">
            <div class="card-head"><span class="card-title">界面</span></div>
            <div class="setting-row">
              <div><b>夜间护眼模式</b><span>低亮度柔和配色，适合长时间值守</span></div>
              <button class="switch" :class="{ on: nightMode }" role="switch" :aria-checked="nightMode"
                @click="toggleTheme"><span class="switch-knob"></span></button>
            </div>
            <div class="setting-row">
              <div><b>侧边栏默认折叠</b><span>只显示图标，点击顶部音乐图标可随时切换</span></div>
              <button class="switch" :class="{ on: sidebarCollapsed }" role="switch" :aria-checked="sidebarCollapsed"
                @click="toggleSidebar"><span class="switch-knob"></span></button>
            </div>
          </section>

          <section class="card">
            <div class="card-head">
              <span class="card-title">上传节奏（秒）</span>
              <button class="btn tiny primary" :disabled="paceSaving" @click="savePace">
                {{ paceSaving ? '保存中…' : '保存' }}
              </button>
            </div>
            <div class="pace-grid">
              <label class="daily-label">单步操作间隔 · 下限<input type="number" step="0.1" min="0" v-model.number="paceForm.action_delay_min" /></label>
              <label class="daily-label">单步操作间隔 · 上限<input type="number" step="0.1" min="0" v-model.number="paceForm.action_delay_max" /></label>
              <label class="daily-label">每首歌间隔 · 下限<input type="number" step="0.5" min="0" v-model.number="paceForm.song_interval_min" /></label>
              <label class="daily-label">每首歌间隔 · 上限<input type="number" step="0.5" min="0" v-model.number="paceForm.song_interval_max" /></label>
            </div>
            <p class="hint">每次操作与每首歌之间在该区间内随机停顿，数值越大越保守、越不易触发平台风控。</p>
          </section>

          <section class="card">
            <div class="card-head"><span class="card-title">日志与运行信息</span></div>
            <div class="setting-row">
              <div><b>本地运行日志</b><span>成功与失败全部保存，自动保留 30 天</span></div>
              <button class="icon-act" title="打开日志目录" @click="openLogsDir" v-html="actIconSvg('folder', 15)"></button>
            </div>
            <div class="kv"><span>版本</span><code>{{ health?.version }}</code></div>
            <div class="kv"><span>已接入模块</span><code>{{ health?.modules?.join(', ') }}</code></div>
          </section>
        </template>
      </div>
    </main>

    <!-- 作品库添加歌曲弹窗：批量上传 / 主文件名自动配对 / 日期选择 -->
    <transition name="fade">
      <div v-if="addSongsOpen" class="modal-mask" @click.self="!addSongsBusy && (addSongsOpen = false)">
        <div class="modal add-songs-modal">
          <div class="modal-head">
            <span>添加歌曲到作品库</span>
            <button class="close" :disabled="addSongsBusy" title="关闭"
              @click="addSongsOpen = false"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <div class="add-songs-top">
            <label class="daily-label add-songs-date-label">添加日期
              <input type="date" v-model="addSongsDate" />
            </label>
            <span class="hint">将添加到所选日期的作品库</span>
          </div>
          <div class="add-songs-drop" :class="{ drag: addSongsDrag }"
            @dragover.prevent="addSongsDrag = true" @dragleave.prevent="addSongsDrag = false"
            @drop.prevent="onAddSongsDrop">
            <input ref="addSongsInput" type="file" multiple class="add-songs-file-input"
              accept=".mp3,.wav,.m4a,.flac,.jpg,.jpeg,.png,.webp,.txt,.lrc"
              @change="onAddSongsFiles($event.target.files); $event.target.value = ''" />
            <button class="btn" :disabled="addSongsBusy" @click="addSongsInput?.click()">选择文件</button>
            <span>或将音频 / 封面 / 歌词拖到此处</span>
          </div>
          <p class="hint">音频必填，封面与歌词可选；同名文件自动配对；一次最多 20 首。</p>
          <div v-if="addSongsWarnings.length" class="add-songs-warnings">
            <div v-for="(w, i) in addSongsWarnings" :key="i">{{ w }}</div>
          </div>
          <div class="add-songs-list">
            <div v-for="g in addSongsPreview" :key="g.key" class="add-songs-item">
              <div class="add-songs-item-main">
                <input class="add-songs-title" :value="addSongsTitles[g.key] ?? g.defaultTitle"
                  placeholder="歌曲标题" maxlength="120" @input="addSongsTitles[g.key] = $event.target.value" />
                <div class="add-songs-item-meta">
                  <span>♪ {{ g.audio.name }}（{{ formatFileSize(g.audio.size) }}{{ addSongsDurations[g.key] ? ' · ' + addSongsDurations[g.key] : '' }}）</span>
                  <span :class="{ ok: !!g.cover }">封面：{{ g.cover ? g.cover.name : '无' }}</span>
                  <span :class="{ ok: !!g.lyric }">歌词：{{ g.lyric ? g.lyric.name + ' · ' + (addSongsLyricChars[g.key] ?? 0) + ' 字' : '无' }}</span>
                </div>
              </div>
              <button class="icon-act danger" title="移除这首" @click="removeAddSongsPreview(g.key)"
                v-html="actIconSvg('trash', 14)"></button>
            </div>
            <div v-if="!addSongsPreview.length" class="empty">尚未选择音频文件</div>
          </div>
          <div class="modal-foot">
            <span class="add-songs-count">共 {{ addSongsPreview.length }} 首</span>
            <button class="btn" :disabled="addSongsBusy" @click="addSongsOpen = false">取消</button>
            <button class="btn primary" :disabled="addSongsBusy || !addSongsPreview.length" @click="submitAddSongs">
              {{ addSongsBusy ? '添加中…' : '添加到作品库' }}
            </button>
          </div>
        </div>
      </div>
    </transition>

    <!-- 歌词弹窗 -->
    <transition name="fade">
      <div v-if="lyricModal" class="modal-mask" @click.self="lyricModal = ''">
        <div class="modal">
          <div class="modal-head">
            <span>{{ lyricModal.title }}</span>
            <button class="close" @click="lyricModal = ''"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <div class="modal-meta">{{ lyricModal.duration }} · {{ lyricModal.genre }}</div>
          <pre class="modal-lyric">{{ lyricModal.lyric }}</pre>
        </div>
      </div>
    </transition>

    <!-- 每日定稿歌曲：完整制作详情编辑弹窗 -->
    <transition name="fade">
      <div v-if="dailyEdit" class="modal-mask" @click.self="dailyEdit = null">
        <div class="modal daily-modal">
          <div class="modal-head">
            <span>{{ dailyEdit.id }} · 制作详情</span>
            <button class="close" @click="dailyEdit = null"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <div class="daily-body">
            <div class="daily-grid">
              <label class="daily-label">歌名<input v-model="dailyEdit.标题" class="daily-title-input" placeholder="输入歌名" /></label>
              <label class="daily-label">类型<input v-model="dailyEdit.类型" placeholder="类型" /></label>
              <label class="daily-label">音色<input v-model="dailyEdit.音色" placeholder="音色" /></label>
              <label class="daily-label">平台
                <UiSelect v-model="dailyEdit.平台" size="sm" :options="dailyEditPlatformOptions" />
              </label>
              <label class="check daily-check"><input type="checkbox" v-model="dailyEdit.纯音乐" /> 纯音乐</label>
            </div>
            <div v-if="dailyEdit.header" class="daily-section">
              <div class="daily-sec-label">总纲 / 开头说明</div>
              <textarea v-model="dailyEdit.header" class="daily-sec-input" rows="3"></textarea>
            </div>
            <div v-for="(sec, idx) in dailyEdit.sections" :key="idx" class="daily-section">
              <div class="daily-sec-label">{{ sec.label }}</div>
              <textarea v-model="sec.body" class="daily-sec-input"
                :rows="sec.label.includes('定稿') ? 12 : 3"></textarea>
            </div>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="dailyEdit = null">取消</button>
            <button class="btn primary" :disabled="dailySaving" @click="saveDailyEdit">
              {{ dailySaving ? '保存中…' : '保存修改' }}
            </button>
          </div>
        </div>
      </div>
    </transition>

    <!-- 创作设置：AI API + 妙响模型 -->
    <transition name="fade">
      <div v-if="creatorSettingsOpen" class="modal-mask" @click.self="creatorSettingsOpen = false">
        <div class="modal creator-settings-modal">
          <div class="modal-head">
            <span>创作设置</span>
            <button class="close" @click="creatorSettingsOpen = false"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <p class="hint">AI API 用于「AI 写词」模式，支持各类 OpenAI 兼容接口，填写地址与模型后自动识别服务商；妙响生成复用已登录的汽水账号与登录态。</p>
          <div class="creator-settings-grid">
            <label class="daily-label">AI 接口地址
              <input v-model="creatorSettingsForm.deepseek_base_url" placeholder="https://api.deepseek.com" />
            </label>
            <label class="daily-label">AI 模型
              <input v-model="creatorSettingsForm.deepseek_model" placeholder="deepseek-chat" />
            </label>
            <label class="daily-label">AI API Key
              <input type="password" v-model="creatorSettingsForm.deepseek_api_key" autocomplete="off"
                :placeholder="creatorSettingsMeta?.deepseek_api_key_set ? '已配置 ' + creatorSettingsMeta.deepseek_api_key_masked + '，留空保持不变' : 'sk-...'" />
            </label>
            <label class="daily-label">默认妙响模型
              <UiSelect v-model="creatorSettingsForm.miaoxiang_model" :options="creatorModelOptions" />
            </label>
            <div class="daily-label">单首生成超时（秒）
              <div class="stepper">
                <button type="button" :disabled="creatorSettingsForm.gen_timeout_sec <= 120" @click="stepCreatorTimeout(-60)">−</button>
                <input type="number" min="120" max="3600" v-model.number="creatorSettingsForm.gen_timeout_sec" />
                <button type="button" :disabled="creatorSettingsForm.gen_timeout_sec >= 3600" @click="stepCreatorTimeout(60)">+</button>
              </div>
            </div>
            <div class="creator-api-detect">
              <span>自动识别服务商</span>
              <b>{{ settingsAiProvider }}</b>
              <em>{{ creatorSettingsMeta?.deepseek_api_key_set ? '已配置 Key · ' + creatorSettingsMeta.deepseek_api_key_masked : '尚未配置 Key' }}</em>
            </div>
            <label class="creator-headless">
              <input type="checkbox" v-model="creatorSettingsForm.headless" />
              <span><b>无头模式</b><em>后台静默运行 Edge，不弹出浏览器窗口</em></span>
            </label>
          </div>
          <div class="modal-foot creator-settings-foot">
            <button class="btn" :disabled="creatorTesting || creatorSaving" @click="testCreatorDeepseek">
              {{ creatorTesting ? '测试中…' : '保存并测试 AI API' }}
            </button>
            <span style="flex:1"></span>
            <button class="btn" @click="creatorSettingsOpen = false">取消</button>
            <button class="btn primary" :disabled="creatorSaving" @click="saveCreatorSettings()">
              {{ creatorSaving ? '保存中…' : '保存' }}
            </button>
          </div>
        </div>
      </div>
    </transition>

    <!-- 预览选题：编辑歌名与歌词 -->
    <transition name="fade">
      <div v-if="creatorEdit" class="modal-mask" @click.self="creatorEdit = null">
        <div class="modal creator-edit-modal">
          <div class="modal-head">
            <span>{{ creatorEdit.id }} · 编辑选题</span>
            <button class="close" @click="creatorEdit = null"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <div class="creator-edit-body">
            <div class="daily-section">
              <div class="daily-sec-label">歌名</div>
              <input v-model="creatorEdit.title" class="daily-title-input" placeholder="输入歌名" />
            </div>
            <div class="daily-section">
              <div class="daily-sec-label">歌词（定稿，逐字演唱）</div>
              <textarea v-model="creatorEdit.lyrics" class="daily-sec-input" rows="14"></textarea>
            </div>
          </div>
          <div class="modal-foot">
            <button class="btn" @click="creatorEdit = null">取消</button>
            <button class="btn primary" :disabled="creatorSavingTrack" @click="saveTrackEdit">
              {{ creatorSavingTrack ? '保存中…' : '保存修改' }}
            </button>
          </div>
        </div>
      </div>
    </transition>

    <!-- 平台账号登录：仅展示登录过平台的历史用户名 -->
    <transition name="fade">
      <div v-if="accountModal" class="modal-mask" @click.self="accountModal = false">
        <div class="modal account-modal">
          <div class="modal-head">
            <span>平台账号登录</span>
            <button class="close" @click="accountModal = false"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <p class="hint">选择平台与历史登录用户名后，在弹出的浏览器中自行登录；登录态自动记住，下次无需重复登录。</p>
          <div class="account-form">
            <UiSelect v-model="accountForm.platform" :options="accountPlatformOptions" />
            <UiSelect v-model="accountForm.user" :options="accountUserOptions" placeholder="选择历史登录用户" />
            <button class="btn primary" @click="loginAccount">登录</button>
          </div>
          <div class="account-list">
            <div v-for="h in accountHistory.slice().reverse()" :key="h.platform + '_' + h.name" class="account-list-item">
              <span class="account-plat">{{ accountPlatforms.find(p => p.id === h.platform)?.label || h.platform }}</span>
              <span class="account-name">{{ h.name }}</span>
              <span class="account-source">{{ h.last_login || '历史登录' }}</span>
              <button class="icon-act danger" title="删除历史账号" @click="removeHistory(h.platform, h.name)" v-html="actIconSvg('trash', 14)"></button>
            </div>
            <div v-if="!accountHistory.length" class="empty">暂无历史登录用户</div>
          </div>
        </div>
      </div>
    </transition>

    <!-- 手动输入上传文件夹路径（浏览器模式或原生选择框不可用时降级） -->
    <transition name="fade">
      <div v-if="folderPickerOpen" class="modal-mask" @click.self="folderPickerOpen = false">
        <div class="modal">
          <div class="modal-head">
            <span>选择上传文件夹</span>
            <button class="close" @click="folderPickerOpen = false"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <p class="hint">请输入歌曲文件夹的完整路径（支持根目录或 songs / 音频 子目录，只读扫描，不会修改文件夹内容）：</p>
          <input v-model="folderPathInput" class="folder-path-input" placeholder="例如 D:\歌曲素材\2026-12-24" @keyup.enter="confirmManualFolder" />
          <div class="modal-foot">
            <button class="btn" @click="folderPickerOpen = false">取消</button>
            <button class="btn primary" @click="confirmManualFolder">校验并添加</button>
          </div>
        </div>
      </div>
    </transition>

    <!-- 删除歌曲二次确认弹窗（作品库 / 创作成品库共用） -->
    <transition name="fade">
      <div v-if="deleteSongConfirm" class="modal-mask" @click.self="deleteSongConfirm = null">
        <div class="modal delete-confirm-modal">
          <div class="modal-head">
            <span>确认删除歌曲</span>
            <button class="close" @click="deleteSongConfirm = null"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <p class="delete-confirm-body">
            确定要删除 <b>《{{ deleteSongConfirm.title }}》</b> 吗？<br />
            <span>{{ deleteSongConfirm.subtitle }}</span><br />
            <em>将同时移除音频、封面与歌词文件，删除后不可恢复。</em>
          </p>
          <div class="modal-foot">
            <button class="btn" @click="deleteSongConfirm = null">取消</button>
            <button class="btn danger" @click="confirmDeleteSong">确认删除</button>
          </div>
        </div>
      </div>
    </transition>

    <!-- 定稿库批量删除二次确认弹窗（仅移除每日定稿库，不涉及音频文件） -->
    <transition name="fade">
      <div v-if="deleteDailyConfirm" class="modal-mask" @click.self="deleteDailyConfirm = null">
        <div class="modal delete-confirm-modal">
          <div class="modal-head">
            <span>确认删除所选定稿</span>
            <button class="close" @click="deleteDailyConfirm = null"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <p class="delete-confirm-body">
            确定要删除所选 <b>{{ deleteDailyConfirm.titles.length }}</b> 首定稿吗？<br />
            <span class="delete-daily-list">{{ deleteDailyConfirm.titles.join('、') }}</span>
            将从每日定稿库永久移除并同步更新每日数量，写回前自动备份到 data/_backups/，不可在界面恢复。
          </p>
          <div class="modal-foot">
            <button class="btn" @click="deleteDailyConfirm = null">取消</button>
            <button class="btn danger" @click="confirmDeleteDailyTracks">确认删除</button>
          </div>
        </div>
      </div>
    </transition>

    <!-- 报表字段释义弹窗（覆盖图3 10 字段与全平台口径说明） -->
    <transition name="fade">
      <div v-if="fieldMetaOpen" class="modal-mask" @click.self="fieldMetaOpen = false">
        <div class="modal field-meta-modal">
          <div class="modal-head">
            <span>字段释义与口径说明</span>
            <button class="close" @click="fieldMetaOpen = false"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <div class="field-meta-tabs">
            <button v-for="tab in [{ value: 'all', label: '全部平台' }, ...reportGroups.map(g => ({ value: g.platform, label: g.label }))]"
              :key="tab.value" type="button" class="btn tiny"
              :class="{ primary: fieldMetaGroup === tab.value }" @click="fieldMetaGroup = tab.value; fieldMetaFocus = ''">{{ tab.label }}</button>
          </div>
          <div class="field-meta-body">
            <div v-for="group in fieldMetaGroups()" :key="group.platform" class="field-meta-section">
              <h4>{{ group.label }} · 字段释义</h4>
              <div v-for="(m, i) in group.field_meta || []" :key="m.column + '_' + i" class="field-meta-row"
                :class="{ focus: !!fieldMetaFocus && fieldMetaFocus === m.column && fieldMetaGroup === group.platform }">
                <div class="field-meta-title"><b>{{ m.label }}</b><span class="field-meta-group">{{ m.group }}</span></div>
                <div class="field-meta-desc">{{ m.desc }}<em v-if="m.unit">（单位：{{ m.unit }}）</em></div>
                <div class="field-meta-source">来源：{{ m.source }}</div>
                <div v-if="m.note" class="field-meta-note">{{ m.note }}</div>
              </div>
            </div>
          </div>
          <div class="modal-foot"><button class="btn primary" @click="fieldMetaOpen = false">知道了</button></div>
        </div>
      </div>
    </transition>

    <!-- 运行日志弹窗：读取本地完整日志（保留 30 天） -->
    <transition name="fade">
      <div v-if="logLoading || logModal" class="modal-mask" @click.self="logModal = null">
        <div class="modal log-modal">
          <div class="modal-head">
            <span>运行日志{{ logModal ? ' · ' + logModal.title : '' }}</span>
            <button class="close" @click="logModal = null; logLoading = false"><span v-html="uiIconSvg('close', 16)"></span></button>
          </div>
          <div v-if="logModal" class="modal-meta">状态：{{ logModal.status }} · {{ logModal.createdAt }} · 本地保存 30 天</div>
          <div v-else class="modal-meta skel skel-line" style="width: 40%; margin-top: 8px"></div>
          <pre v-if="logModal" class="logbox modal-logbox">{{ logModal.lines.join('\n') || '（暂无日志）' }}</pre>
          <div v-else class="logbox modal-logbox skel-list">
            <div v-for="n in 8" :key="n" class="skel skel-line" :style="{ width: (45 + (n * 13) % 50) + '%' }"></div>
          </div>
        </div>
      </div>
    </transition>

    <!-- 共用右侧完整播放器抽屉：创作页与作品库共用同一套状态与音频元素 -->
    <transition name="fade">
      <aside v-if="player.open && currentTrack" class="player-drawer">
        <div class="cpd-head">
          <div class="cpd-head-left">
            <span class="cpd-title">播放器</span>
            <span class="cpd-count">{{ player.index + 1 }} / {{ player.list.length }}</span>
          </div>
          <button class="icon-btn" title="关闭播放器" @click="closePlayer" v-html="uiIconSvg('close', 16)"></button>
        </div>
        <div class="cpd-body">
          <div class="cpd-cover-wrap">
            <div class="cpd-cover">
              <img v-if="currentTrack.cover_url" :src="currentTrack.cover_url" :alt="currentTrack.title" />
              <span v-else class="cover-ph">♫</span>
            </div>
            <span v-if="player.playing" class="cpd-live-badge"><i></i>正在播放</span>
          </div>
          <div class="cpd-meta">
            <b class="cpd-song-title" :title="currentTrack.title">{{ currentTrack.title || '未命名' }}</b>
            <span class="cpd-song-sub">{{ currentTrack.type || (player.source === 'library' ? '作品库' : player.source === 'search' ? '搜索结果' : creatorSelected?.config?.theme) }}</span>
            <span class="cpd-song-sub">{{ currentTrack.date || player.date }}{{ currentTrack.voice ? ' · ' + currentTrack.voice : '' }}</span>
          </div>

          <div class="cpd-console">
            <div class="cpd-progress">
              <input type="range" class="player-range" min="0" :max="player.duration || 0" step="0.1"
                :value="player.currentTime" @input="onSeekInput" />
              <div class="cpd-time"><span>{{ fmtSec(player.currentTime) }}</span><span>{{ fmtSec(player.duration) }}</span></div>
            </div>
            <div class="cpd-controls">
              <button class="cpd-icon-btn" :class="{ on: player.shuffle }" title="随机播放" @click="togglePlayerShuffle" v-html="playerIconSvg('shuffle', 16)"></button>
              <button class="cpd-icon-btn" title="上一首" @click="playerPrev" v-html="playerIconSvg('prev', 18)"></button>
              <button class="cpd-play-btn" :title="player.playing ? '暂停' : '播放'" @click="playerTogglePlay"
                v-html="playerIconSvg(player.playing ? 'pause' : 'play', 19, true)"></button>
              <button class="cpd-icon-btn" title="下一首" @click="playerNext" v-html="playerIconSvg('next', 18)"></button>
              <button class="cpd-icon-btn" :class="{ on: player.repeat !== 'list' }" :title="playerRepeatLabels[player.repeat]" @click="cyclePlayerRepeat" v-html="playerIconSvg('repeat', 16)"></button>
            </div>
            <div class="cpd-extras">
              <div class="cpd-extra">
                <button class="cpd-mini-btn" :title="player.muted ? '取消静音' : '静音'" @click="togglePlayerMute"
                  v-html="playerIconSvg(player.muted ? 'mute' : 'volume', 15)"></button>
                <input type="range" class="player-range vol" min="0" max="1" step="0.01" :value="player.muted ? 0 : player.volume" @input="setPlayerVolume" />
              </div>
              <label class="cpd-speed">倍速
                <UiSelect size="sm" :model-value="player.speed" :options="creatorSpeedOptions" @change="setPlayerSpeed" />
              </label>
            </div>
          </div>

          <div class="cpd-tabs platform-tabs">
            <button :class="['plat-tab', { active: player.tab === 'lyrics' }]" @click="switchPlayerTab('lyrics')">歌词</button>
            <button :class="['plat-tab', { active: player.tab === 'list' }]" @click="switchPlayerTab('list')">播放列表 {{ player.list.length }}</button>
          </div>
          <div v-if="player.tab === 'lyrics'" ref="playerLyricsEl" class="cpd-lyrics">
            <div v-for="(ln, i) in player.lrc" :key="i"
              :class="['cpd-lyric-line', { active: player.lrc[0]?.time >= 0 && i === player.activeLrc, clickable: ln.time >= 0 }]"
              @click="seekLrcLine(ln)">{{ ln.text }}</div>
            <div v-if="!player.lrc.length" class="cpd-lyric-empty">暂无歌词</div>
          </div>
          <div v-else class="cpd-playlist">
            <div v-for="(item, i) in player.list" :key="item.audio_url + '_' + i"
              :class="['cpd-list-item', { active: i === player.index }]" @click="playerJump(i)">
              <span class="cpd-list-idx">{{ String(i + 1).padStart(2, '0') }}</span>
              <div class="cpd-list-info"><b>{{ item.title || '未命名' }}</b><span>{{ item.duration || '—' }} · {{ item.type || item.batchTheme || '' }}</span></div>
              <span class="cpd-list-dur">{{ i === player.index && player.playing ? '播放中' : '' }}</span>
            </div>
          </div>
        </div>
      </aside>
    </transition>

    <audio ref="audioEl" @ended="onAudioEnded" @timeupdate="onAudioTimeUpdate" @loadedmetadata="onAudioMeta" @play="onAudioPlay" @pause="onAudioPause" style="display:none"></audio>
    <transition name="fade"><div v-if="toast" :class="['toast', toastType]">{{ toast }}</div></transition>

    <!-- 无边框窗口的 8 方向隐形拉伸热区（不产生任何系统边框） -->
    <template v-if="isDesktop">
      <div v-for="d in ['n','s','e','w','nw','ne','sw','se']" :key="d"
        :class="['resize-handle', 'resize-' + d]"
        @mousedown="startResize(d, $event)"></div>
    </template>
  </div>
</template>

<style>
:root {
  color-scheme: light;
  --theme-colors: background-color .32s ease, color .32s ease, border-color .32s ease, box-shadow .32s ease, fill .32s ease, stroke .32s ease;
  --bg: #f5f6f8;
  --card: #ffffff;
  --surface: #f7f8fa;
  --surface-hover: #f0f3f8;
  --placeholder: #e9ecf1;
  --skel-hi: #f4f6f9;
  --bar: #eceff3;
  --ink: #1f2329;
  --nav-ink: #5a6270;
  --muted: #8a9099;
  --line: #ebedf0;
  --brand: #2f6feb;
  --brand-soft: #eef3ff;
  --ok: #16a34a;
  --warn: #d97706;
  --err: #dc2626;
  --ok-soft: #dcfce7;
  --warn-soft: #fef3c7;
  --err-soft: #fee2e2;
  --danger-border: #fecaca;
  --console-bg: #1c2431;
  --console-ink: #d1d5db;
  --modal-ink: #3a4250;
  --mask: rgba(20, 26, 36, .4);
  --shadow: 0 16px 48px rgba(20, 30, 50, .18);
  --ease-side: cubic-bezier(.22, 1, .36, 1);
}
[data-theme="night"] {
  color-scheme: dark;
  --bg: #1a1918;
  --card: #242322;
  --surface: #2b2a28;
  --surface-hover: #33312e;
  --placeholder: #383633;
  --skel-hi: #46433f;
  --bar: #363431;
  --ink: #e8e4de;
  --nav-ink: #c0bab2;
  --muted: #948e86;
  --line: #35332f;
  --brand: #7ea8ee;
  --brand-soft: #2c3544;
  --ok: #5cc984;
  --warn: #e0a54e;
  --err: #e87777;
  --ok-soft: #22352a;
  --warn-soft: #3a3020;
  --err-soft: #3b2424;
  --danger-border: #5a3333;
  --console-bg: #141312;
  --console-ink: #cfcbc4;
  --modal-ink: #ddd8d0;
  --mask: rgba(0, 0, 0, .62);
  --shadow: 0 16px 48px rgba(0, 0, 0, .5);
}
* { box-sizing: border-box; }
body { margin: 0; font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; color: var(--ink); background: var(--bg); }
.shell { display: flex; height: 100vh; overflow: hidden; }

/* 左侧导航：固定不随内容滚动，导航项连续排列；点击音乐图标丝滑折叠为仅图标 */
.sidebar { width: 168px; height: 100vh; background: var(--card); border-right: 1px solid var(--line); display: flex; flex-direction: column; flex-shrink: 0; overflow-x: hidden; overflow-y: auto; will-change: width; transition: width .34s var(--ease-side), background-color .25s ease, color .25s ease, border-color .25s ease; }
.brand { width: 100%; display: flex; align-items: center; gap: 12px; padding: 22px 14px; border: 0; background: transparent; color: var(--ink); cursor: pointer; text-align: left; transition: gap .34s var(--ease-side); }
.brand:hover { background: var(--surface); }
.brand-mark { width: 36px; height: 36px; display: grid; place-items: center; color: var(--brand); flex-shrink: 0; }
.brand-mark svg { display: block; }
.brand-title { font-size: 16px; font-weight: 600; letter-spacing: .01em; }
.nav-groups { padding: 8px 12px; flex: 1; transition: padding .34s var(--ease-side); }
.nav-group { margin-bottom: 0; }
.nav-item { width: 100%; display: flex; align-items: center; gap: 12px; padding: 11px 12px; margin-bottom: 0; border: 0; border-radius: 8px; background: transparent; color: var(--nav-ink); font-size: 14px; cursor: pointer; text-align: left; transition: gap .34s var(--ease-side), background-color .2s ease, color .2s ease; }
.nav-item:hover { background: var(--surface); }
.nav-item.active { background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.nav-icon { width: 20px; height: 20px; display: grid; place-items: center; flex-shrink: 0; }
.nav-icon svg { display: block; width: 19px; height: 19px; }
.badge { margin-left: auto; background: var(--brand); color: #fff; border-radius: 10px; padding: 1px 7px; font-size: 11px; }
/* 文案与角标随宽度一起收缩淡出，避免 display:none 的瞬跳 */
.brand-title, .nav-item > span:not(.nav-icon), .side-foot span {
  white-space: nowrap; overflow: hidden; max-width: 180px; opacity: 1;
  transition: max-width .34s var(--ease-side), opacity .22s ease, padding .34s var(--ease-side), margin .34s var(--ease-side), var(--theme-colors);
}
.side-foot { padding: 16px 28px; border-top: 1px solid var(--line); font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 8px; white-space: nowrap; transition: gap .34s var(--ease-side); }
.status-dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
.status-dot.on { background: var(--ok); } .status-dot.off { background: var(--warn); }
.sidebar.collapsed { width: 64px; }
.sidebar.collapsed .brand,
.sidebar.collapsed .nav-item,
.sidebar.collapsed .side-foot { gap: 0; }
.sidebar.collapsed .nav-groups { padding: 8px 10px; }
.sidebar.collapsed .brand-title,
.sidebar.collapsed .nav-item > span:not(.nav-icon),
.sidebar.collapsed .side-foot span { max-width: 0; opacity: 0; padding-left: 0; padding-right: 0; margin-left: 0; }

.main { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.topbar { flex-shrink: 0; height: 44px; background: var(--card); border-bottom: 1px solid var(--line); display: flex; align-items: center; justify-content: space-between; }
.window-drag { flex: 1; height: 100%; display: flex; align-items: center; padding-left: 32px; }
.topbar h1 { font-size: 14px; margin: 0; font-weight: 600; }
.topbar-actions { display: flex; height: 100%; align-items: center; }
.tool-group { display: flex; height: 100%; align-items: center; gap: 2px; padding: 0 10px 0 6px; }
.topbar-sep { width: 1px; height: 18px; background: var(--line); margin: 0 6px 0 0; flex-shrink: 0; }
.win-group { display: flex; height: 100%; align-items: stretch; }
.icon-btn { width: 32px; height: 32px; padding: 0; border: 0; border-radius: 7px; background: transparent; color: var(--muted); cursor: pointer; display: inline-grid; place-items: center; line-height: 1; flex-shrink: 0; }
.icon-btn svg { display: block; }
.icon-btn:hover { background: var(--surface); color: var(--ink); }
.win-btn { width: 40px; height: 100%; border-radius: 0; }
.win-btn.close { width: 40px; height: 100%; border-radius: 0; }
.win-btn:hover { background: var(--surface); color: var(--ink); }
.win-btn.close:hover { background: var(--err); color: #fff; }
.content { flex: 1; min-height: 0; padding: 28px 32px; overflow-y: auto; }

/* 全站骨架屏：统一流光占位，主题自适应 */
@keyframes skel-shimmer { 0% { background-position: 200% 0; } 100% { background-position: -200% 0; } }
.skel {
  background: linear-gradient(90deg, var(--placeholder) 25%, var(--skel-hi) 50%, var(--placeholder) 75%);
  background-size: 200% 100%; animation: skel-shimmer 1.5s ease-in-out infinite; border-radius: 6px;
}
.skel-line { height: 12px; }
.skel-title { height: 18px; width: 42%; }
.skel-pill { height: 24px; width: 76px; border-radius: 12px; }
.skel-list { display: flex; flex-direction: column; gap: 10px; }
.skel-stack { display: flex; flex-direction: column; gap: 8px; }
.skel-row { display: flex; align-items: center; gap: 16px; padding: 12px 16px; background: var(--surface); border-radius: 12px; }
.skel-cover { width: 56px; height: 56px; border-radius: 10px; flex-shrink: 0; }
.skel-row-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 9px; }
.skel-row-actions { display: flex; gap: 8px; flex-shrink: 0; }
.skel-play-card { background: var(--surface); border-radius: 12px; padding: 20px 22px; display: flex; flex-direction: column; gap: 16px; }
.skel-daily-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.skel-daily-item { height: 46px; border-radius: 8px; }
.skel-table-row { display: flex; align-items: center; gap: 12px; padding: 12px 14px; background: var(--surface); border-radius: 8px; }
.skel-tile { background: var(--surface); border-radius: 10px; padding: 16px 18px; min-height: 82px; display: flex; flex-direction: column; gap: 10px; }
@media (prefers-reduced-motion: reduce) { .skel { animation: none; } }

/* 卡片模块化：独立卡片 + 留白分隔 */
.card { background: var(--card); border-radius: 14px; padding: 24px 28px; margin-bottom: 24px; }
.card:last-child { margin-bottom: 0; }
.card-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 20px; gap: 12px; }
.card-title { font-size: 15px; font-weight: 600; }
.card-meta { font-size: 12px; color: var(--muted); white-space: nowrap; }
.head-actions { display: flex; align-items: center; gap: 12px; }
.head-actions .head-select { width: 168px; flex: 0 0 168px; }
.head-actions .head-select .ui-select-trigger { height: 34px; padding: 0 10px; font-size: 12.5px; border-radius: 8px; }
.login-status-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 8px 12px; margin-bottom: 14px; background: var(--surface); border: 1px solid var(--line); border-radius: 9px; }
.login-status-label { font-size: 12px; color: var(--muted); flex-shrink: 0; }
.login-badge { display: inline-flex; align-items: center; gap: 5px; padding: 3px 10px; border-radius: 12px; background: var(--brand-soft); color: var(--brand); font-size: 12px; }
.login-badge b { font-weight: 600; }
.login-badge em { font-style: normal; color: var(--ink); }
.login-none { font-size: 12px; color: var(--warn); }
.login-go { margin-left: auto; }
.platform-warn { margin: 8px 0 0; padding: 8px 12px; border-radius: 8px; background: var(--warn-soft); color: var(--warn); font-size: 12.5px; }
.head-left { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; min-width: 0; }
.platform-tabs { display: inline-flex; align-items: center; gap: 3px; background: var(--surface); border-radius: 8px; padding: 3px; }
.plat-tab { border: 0; background: transparent; color: var(--muted); font-size: 12px; padding: 5px 10px; border-radius: 6px; cursor: pointer; white-space: nowrap; transition: background-color .2s ease, color .2s ease; }
.plat-tab:hover { color: var(--ink); }
.plat-tab.active { background: var(--brand-soft); color: var(--brand); font-weight: 600; }

/* 播放数据卡片 */
.play-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }
.play-item { background: var(--surface); border-radius: 12px; padding: 20px 22px; }
.play-label { font-size: 13px; color: var(--muted); }
.play-value { font-size: 32px; font-weight: 600; margin: 10px 0 6px; font-variant-numeric: tabular-nums; letter-spacing: -.02em; }
.play-cover { font-size: 11px; color: var(--muted); }
.delta { font-size: 12px; font-weight: 500; margin-left: 8px; vertical-align: 6px; }
.delta.up { color: var(--ok); } .delta.down { color: var(--warn); }
.work-dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 7px; vertical-align: 1px; }
.work-dot.ok { background: var(--ok); } .work-dot.err { background: var(--err); }
.work-dot.off { background: var(--muted); } .work-dot.warn { background: var(--warn); }

/* 快速操作 */
.quick-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.quick { display: flex; flex-direction: column; gap: 5px; padding: 18px 20px; border: 0; border-radius: 10px; background: var(--surface); cursor: pointer; text-align: left; }
.quick:hover { background: var(--brand-soft); }
.quick:disabled { opacity: .6; cursor: default; }
.quick-icon { display: grid; place-items: center; color: var(--brand); margin-bottom: 4px; }
.quick-icon svg { width: 20px; height: 20px; display: block; }
.quick b { font-size: 14px; color: var(--ink); }
.quick:hover b { color: var(--brand); }
.quick.active { background: var(--brand-soft); }
.quick-progress { display: block; width: 100%; height: 4px; border-radius: 4px; background: var(--bar); overflow: hidden; margin-top: 4px; }
.quick-progress i { display: block; height: 100%; background: var(--brand); border-radius: 4px; transition: width .35s ease; }
.quick > span:not(.quick-icon):not(.quick-progress) { font-size: 12px; color: var(--muted); }

/* 运行记录 */
.job-status { padding: 2px 9px; border-radius: 10px; font-size: 11px; background: var(--bg); color: var(--muted); }
.job-status.running { background: var(--brand-soft); color: var(--brand); }
.job-status.succeeded { background: var(--ok-soft); color: var(--ok); }
.job-status.failed { background: var(--err-soft); color: var(--err); }
.job-status.cancelled, .job-status.paused { background: var(--warn-soft); color: var(--warn); }
.job-time { color: var(--muted); font-size: 12px; margin-left: auto; }
.logbox { background: var(--console-bg); color: var(--console-ink); padding: 14px 16px; border-radius: 8px; font-size: 12px; line-height: 1.6; max-height: 240px; overflow: auto; white-space: pre-wrap; margin-top: 12px; }

/* 作品库：一个大卡片 + 横向行 */
.lib-toolbar { display: flex; align-items: center; gap: 14px; margin-bottom: 18px; }
.day-select { flex: 0 0 210px; width: 210px; min-width: 0; }
.day-select .ui-select-trigger { height: 38px; padding: 0 12px; font-size: 13px; }
.lib-search { flex: 1; min-width: 0; max-width: 460px; height: 38px; margin-left: auto; display: flex; align-items: center; gap: 8px; padding: 0 10px 0 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--card); transition: border-color .15s ease, box-shadow .15s ease; }
.lib-search:focus-within { border-color: var(--brand); box-shadow: 0 0 0 3px var(--brand-soft); }
.lib-search-icon { display: inline-grid; place-items: center; color: var(--muted); flex-shrink: 0; }
.lib-search-icon svg { display: block; }
.search-input { flex: 1; min-width: 0; width: 100%; height: 100%; padding: 0; border: 0; outline: 0; background: transparent; color: var(--ink); font-size: 13.5px; }
.search-input::placeholder { color: var(--muted); opacity: .55; }
.lib-search-clear { width: 24px; height: 24px; padding: 0; border: 0; border-radius: 6px; background: transparent; color: var(--muted); cursor: pointer; display: grid; place-items: center; flex-shrink: 0; }
.lib-search-clear:hover { background: var(--surface-hover); color: var(--ink); }
.lib-search-clear svg { display: block; }
.search-results { margin-top: 4px; margin-bottom: 16px; display: flex; flex-direction: column; gap: 8px; }

.song-list { display: flex; flex-direction: column; gap: 10px; }
.song-row { display: flex; align-items: center; gap: 18px; background: var(--surface); border-radius: 12px; padding: 12px 16px; }
.song-row:hover { background: var(--surface-hover); }
.song-row.playing { background: var(--brand-soft); box-shadow: inset 0 0 0 1px var(--brand); }
.song-cover { position: relative; width: 84px; height: 84px; flex-shrink: 0; border-radius: 9px; background: var(--placeholder); overflow: hidden; }
.song-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.cover-ph { width: 100%; height: 100%; display: grid; place-items: center; color: var(--muted); font-size: 20px; }
.song-seq { position: absolute; top: 5px; left: 5px; background: rgba(0,0,0,.6); color: #fff; font-size: 11px; padding: 2px 6px; border-radius: 5px; }
.song-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.song-title { font-size: 18px; font-weight: 600; color: var(--ink); }
.song-meta { font-size: 13px; color: var(--muted); }
.song-genre { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.song-actions { display: flex; gap: 8px; flex-shrink: 0; }
.song-actions .btn { padding: 9px 16px; font-size: 14px; }
.btn-playing { background: var(--brand-soft); color: var(--brand); border-color: var(--brand); }
.more-row { margin-top: 18px; text-align: center; }

/* 批量上传等高双卡 */
.upload-duo { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; align-items: stretch; }
.upload-duo .card { margin-bottom: 0; }
.duo-card { height: 520px; display: flex; flex-direction: column; padding: 22px 24px; }
.duo-card .card-head { flex-shrink: 0; margin-bottom: 16px; }
.duo-body { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; }
.progress-body { display: flex; flex-direction: column; gap: 12px; flex-shrink: 0; }
.progress-current { font-size: 16px; font-weight: 600; line-height: 1.5; }
.progress-bar { height: 8px; background: var(--bar); border-radius: 6px; overflow: hidden; }
.progress-fill { height: 100%; background: var(--brand); border-radius: 6px; transition: width .4s ease; }
.progress-meta { font-size: 13px; color: var(--muted); }
.track-head { font-size: 12px; color: var(--muted); margin: 18px 0 8px; padding-top: 14px; border-top: 1px solid var(--line); flex-shrink: 0; }
.upload-track-list { display: flex; flex-direction: column; gap: 4px; }
.upload-track-item { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-radius: 8px; font-size: 13px; background: var(--surface); }
.upload-track-item.doing { background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.upload-track-item.done { color: var(--ok); }
.upload-track-item.failed { color: var(--err); }
.track-state { margin-left: auto; font-size: 12px; flex-shrink: 0; opacity: .85; }
.upload-song-list { display: flex; flex-direction: column; gap: 4px; }
.upload-song-item { display: flex; align-items: center; gap: 12px; padding: 8px 12px; border-radius: 8px; font-size: 14px; }
.upload-song-item.doing { background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.upload-song-item.done { color: var(--ok); }
.upload-song-seq { font-size: 12px; color: var(--muted); min-width: 24px; }
.upload-song-item.doing .upload-song-seq, .upload-track-item.doing .upload-song-seq { color: var(--brand); }
.upload-song-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* 歌词弹窗 */
.modal-mask { position: fixed; inset: 0; background: var(--mask); display: flex; align-items: center; justify-content: center; z-index: 30; }
.modal { width: 560px; max-width: 90vw; background: var(--card); border-radius: 14px; padding: 24px 28px; box-shadow: var(--shadow); }
.delete-confirm-modal { width: 460px; }
.delete-confirm-body { font-size: 13.5px; line-height: 1.8; color: var(--ink); margin: 16px 0 0; }
.delete-confirm-body span { font-size: 12px; color: var(--muted); }
.delete-confirm-body em { font-style: normal; font-size: 12px; color: var(--err); }
.delete-daily-list { display: block; max-height: 120px; overflow-y: auto; margin: 6px 0; line-height: 1.7; word-break: break-all; }
.modal-head { display: flex; align-items: center; justify-content: space-between; font-size: 20px; font-weight: 600; }
.modal-head .close { width: 30px; height: 30px; padding: 0; border: 0; border-radius: 7px; background: transparent; color: var(--muted); cursor: pointer; display: inline-grid; place-items: center; }
.modal-head .close:hover { background: var(--surface); color: var(--ink); }
.modal-head .close svg { display: block; }
.modal-meta { font-size: 13px; color: var(--muted); margin: 8px 0 16px; }
.modal-lyric { font-size: 16px; line-height: 2; color: var(--modal-ink); white-space: pre-wrap; max-height: 55vh; overflow: auto; margin: 0; font-family: inherit; }
.log-modal { width: 760px; max-width: 92vw; }
.modal-logbox { max-height: 62vh; font-family: Consolas, "Courier New", monospace; margin-top: 0; }
/* 添加歌曲弹窗 */
.add-songs-modal { width: 720px; max-width: 94vw; display: flex; flex-direction: column; max-height: 88vh; }
.add-songs-modal .hint { margin: 8px 0 0; font-size: 12px; color: var(--muted); }
.add-songs-top { display: flex; align-items: flex-end; gap: 14px; margin-top: 16px; }
.add-songs-date-label { width: 200px; flex: 0 0 200px; }
.add-songs-top .hint { margin-bottom: 10px; }
.add-songs-drop { display: flex; align-items: center; gap: 12px; margin-top: 14px; padding: 14px 16px; border: 1px dashed var(--line); border-radius: 10px; background: var(--surface); color: var(--muted); font-size: 12.5px; }
.add-songs-drop.drag { border-color: var(--brand); background: var(--brand-soft); }
.add-songs-file-input { display: none; }
.add-songs-warnings { margin-top: 10px; padding: 8px 12px; border-radius: 8px; background: var(--warn-soft); color: var(--warn); font-size: 12px; line-height: 1.7; max-height: 92px; overflow-y: auto; }
.add-songs-list { flex: 1; min-height: 120px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; margin-top: 14px; padding-right: 3px; }
.add-songs-item { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 9px; background: var(--surface); }
.add-songs-item-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.add-songs-title { width: 100%; font-size: 13.5px; font-weight: 600; }
.add-songs-item-meta { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 11.5px; color: var(--muted); }
.add-songs-item-meta span.ok { color: var(--ok); }
.add-songs-count { margin-right: auto; align-self: center; font-size: 12px; color: var(--muted); }
.lib-add-btn { display: inline-flex; align-items: center; gap: 6px; }
.lib-add-btn svg { display: block; }
/* 定稿页：数量增减 + 自定义设置 */
.daily-settings-bar { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; padding: 12px 16px; margin-bottom: 16px; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; }
.daily-count-cell { display: flex; align-items: center; gap: 10px; font-size: 12.5px; color: var(--muted); }
.daily-count-cell .stepper { width: 126px; height: 32px; }
.daily-check-cell { display: inline-flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--ink); cursor: pointer; white-space: nowrap; }
.daily-settings-note { margin-left: auto; font-size: 11.5px; }
/* 定稿三平台：筛选与行内徽标（全部复用日夜主题变量） */
.daily-platform-cell { display: inline-flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--muted); white-space: nowrap; }
.daily-platform-select { width: 160px; max-width: 52vw; flex: 0 1 auto; }
.daily-plat-badge { display: inline-flex; align-items: center; margin-left: 8px; padding: 1px 7px; border-radius: 10px; font-size: 11px; font-weight: 500; vertical-align: 1px; border: 1px solid var(--line); background: var(--surface); color: var(--muted); }
.daily-plat-badge.qishui { color: var(--brand); background: var(--brand-soft); border-color: var(--brand); }
.daily-plat-badge.fanqie { color: var(--warn); background: var(--warn-soft); border-color: var(--warn); }
.daily-plat-badge.tencent { color: var(--ok); background: var(--ok-soft); border-color: var(--ok); }
.daily-modal .daily-grid { grid-template-columns: 1fr 1fr 1.25fr 0.9fr auto; }
.daily-modal .daily-grid > * { min-width: 0; }
@media (max-width: 900px) {
  .daily-platform-cell { flex-wrap: wrap; }
  .daily-modal .daily-grid { grid-template-columns: 1fr 1fr; }
}
.btn.active { background: var(--brand-soft); border-color: var(--brand); color: var(--brand); }
.daily-custom-panel { display: flex; flex-direction: column; gap: 12px; padding: 14px 16px; margin-bottom: 16px; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; }
.daily-custom-panel textarea { width: 100%; resize: vertical; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--card); color: var(--ink); font-size: 12.5px; line-height: 1.7; font-family: inherit; }
.daily-custom-foot { display: flex; justify-content: flex-end; }
.daily-seq { font-size: 16px; font-weight: 600; color: var(--muted); min-width: 28px; }
.daily-modal { width: 860px; max-width: 94vw; display: flex; flex-direction: column; max-height: 88vh; }
.daily-body { flex: 1; min-height: 0; overflow-y: auto; padding: 4px 4px 0 0; }
.daily-grid { display: grid; grid-template-columns: 1fr 1.2fr 1.6fr auto; gap: 12px; align-items: end; margin-bottom: 16px; }
.daily-label { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--muted); }
.daily-title-input { font-size: 14px; font-weight: 600; }
.daily-check { padding-bottom: 10px; white-space: nowrap; }
.daily-section { margin-bottom: 14px; }
.daily-sec-label { font-size: 12px; color: var(--muted); margin-bottom: 6px; }
.daily-sec-input { width: 100%; resize: vertical; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--ink); font-size: 13px; line-height: 1.7; font-family: inherit; }
.modal-foot { display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--line); flex-shrink: 0; }

/* 通用控件 */
.row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
.row label { font-size: 13px; color: var(--muted); min-width: 60px; }
.row .ui-select { width: auto; min-width: 170px; flex: 0 1 260px; }
.row .ui-select-trigger { height: 38px; padding: 0 12px; font-size: 13px; }
input, select { padding: 9px 12px; border: 1px solid var(--line); border-radius: 8px; font-size: 13px; background: var(--card); color: var(--ink); }
input[type=number] { width: 90px; }
.btn { padding: 9px 16px; border: 1px solid var(--line); border-radius: 8px; background: var(--card); color: var(--ink); font-size: 13px; cursor: pointer; }
.btn:hover { border-color: var(--brand); }
.icon-act { width: 30px; height: 28px; padding: 0; border: 1px solid var(--line); border-radius: 7px; background: var(--card); color: var(--nav-ink); cursor: pointer; display: inline-grid; place-items: center; flex-shrink: 0; transition: border-color .15s ease, color .15s ease, background-color .15s ease; }
.icon-act:hover:not(:disabled) { border-color: var(--brand); color: var(--brand); background: var(--brand-soft); }
.icon-act.ghost { border-color: transparent; background: transparent; }
.icon-act.primary { border-color: var(--brand); background: var(--brand); color: #fff; }
.icon-act.primary:hover:not(:disabled) { filter: brightness(1.08); color: #fff; }
.icon-act.danger:hover:not(:disabled) { border-color: var(--err); color: var(--err); background: var(--err-soft); }
.icon-act svg { display: block; }
.icon-act.lyric-word { font-size: 12.5px; font-weight: 600; line-height: 1; }
.icon-act:disabled { opacity: .4; cursor: not-allowed; }
.btn.primary { background: var(--brand); color: #fff; border-color: var(--brand); }
.btn.ghost { background: transparent; }
.btn.tiny { padding: 4px 10px; font-size: 12px; }
.btn.danger { color: var(--err); border-color: var(--danger-border); }
.hint { font-size: 12px; color: var(--muted); line-height: 1.6; margin: 6px 0 0; }
.collector-warn { padding: 12px 16px; margin-bottom: 14px; border-radius: 10px; border: 1px solid var(--warn-border, #e6b86a); background: var(--warn-bg, #fff6e5); color: var(--warn-text, #8a5a00); font-size: 13px; line-height: 1.6; }
.collector-warn code { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; word-break: break-all; }
.hint.warn { color: var(--warn); }
.check, .inline-check { display: inline-flex; align-items: center; gap: 6px; min-width: 0; }
input[type=checkbox] { -webkit-appearance: none; appearance: none; width: 15px; height: 15px; border: 1.5px solid var(--muted); border-radius: 50%; background: var(--card); display: inline-grid; place-items: center; cursor: pointer; padding: 0; flex-shrink: 0; }
input[type=checkbox]:checked { border-color: var(--brand); background: var(--brand); }
input[type=checkbox]:checked::after { content: ''; width: 5px; height: 5px; border-radius: 50%; background: #fff; }
.tip-wrap { position: relative; display: inline-flex; align-items: center; }
.tip-icon { width: 16px; height: 16px; border-radius: 50%; border: 1px solid var(--muted); color: var(--muted); font-size: 11px; font-weight: 600; display: inline-grid; place-items: center; cursor: help; line-height: 1; }
.tip-icon:hover { border-color: var(--brand); color: var(--brand); }
.tip-box { display: none; position: absolute; left: 24px; top: 50%; transform: translateY(-50%); width: 360px; z-index: 20; background: var(--console-bg); color: var(--console-ink); padding: 10px 12px; border-radius: 8px; font-size: 12px; line-height: 1.6; box-shadow: var(--shadow); pointer-events: none; }
.tip-wrap:hover .tip-box, .tip-wrap:focus-within .tip-box { display: block; }
code { background: var(--surface); padding: 2px 6px; border-radius: 4px; font-size: 12px; }
.table-scroll { overflow-x: auto; }
.table-scroll .table { width: max-content; min-width: 100%; }
.table-scroll .table th, .table-scroll .table td { white-space: nowrap; }
.table { width: 100%; border-collapse: collapse; font-size: 13px; }
.tencent-cfg-panel { padding: 14px; margin: 10px 0; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); }
.tencent-cfg-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px 14px; }
.tencent-cfg-grid label { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: var(--muted); }
.tencent-cfg-grid input { width: 100%; }
.tencent-cfg-checks { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; margin-top: 12px; }
.cap-strip { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.cap-pill { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 16px; border: 1px solid var(--line); background: var(--surface); font-size: 12px; color: var(--muted); }
.cap-pill b { color: var(--ink); font-weight: 600; }
.cap-pill em { font-style: normal; }
.cap-pill i { font-style: normal; opacity: .75; }
.cap-pill.on { border-color: var(--ok, #34a853); }
.cap-pill.off { opacity: .72; }
.cap-pill { flex-wrap: wrap; max-width: 100%; }
.cap-reason { display: block; flex-basis: 100%; font-size: 11px; line-height: 1.45; color: var(--muted); }
.collector-results { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; font-size: 12px; }
.collector-results-title { color: var(--muted); font-weight: 600; }
.result-pill { display: inline-flex; align-items: center; gap: 4px; padding: 4px 9px; border-radius: 6px; border: 1px solid var(--line); background: var(--surface); }
.result-pill.ok { border-color: var(--ok, #34a853); }
.result-pill.fail { border-color: var(--err, #d93025); color: var(--err, #d93025); }
.result-pill em { font-style: normal; opacity: .85; }
.report-notices { display: flex; flex-direction: column; gap: 6px; margin: 10px 0 14px; }
.report-notice { display: block; padding: 7px 10px; border-radius: 7px; background: var(--surface); border: 1px solid var(--line); font-size: 12px; line-height: 1.5; color: var(--muted); }
.report-notice.warn { border-color: rgba(217, 48, 37, .35); color: var(--ink); }
.report-group { margin-bottom: 18px; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
.report-group-head { display: flex; align-items: center; gap: 10px; padding: 10px 12px; background: var(--surface); font-size: 13px; }
.report-group-head .btn { margin-left: auto; }
.report-group-time { font-size: 11.5px; color: var(--muted); }
.report-group-reason { padding: 8px 12px; font-size: 12px; line-height: 1.5; color: var(--err, #d93025); background: rgba(217, 48, 37, .06); border-top: 1px solid var(--line); }
.report-group .table th { padding-right: 6px; }
.report-group .table th:first-child, .report-group .table td:first-child { position: sticky; left: 0; z-index: 1; background: var(--card); }
.th-sort { border: 0; background: transparent; color: inherit; font: inherit; cursor: pointer; padding: 0 2px; }
.th-sort:hover { color: var(--brand); }
.sorted-col { color: var(--brand) !important; }
.meta-help { display: inline-flex; align-items: center; justify-content: center; width: 16px; height: 16px; margin-left: 4px; border: 1px solid var(--line); border-radius: 50%; background: var(--card); color: var(--muted); font-size: 10px; line-height: 1; cursor: pointer; vertical-align: middle; }
.meta-help:hover { border-color: var(--brand); color: var(--brand); }
.field-meta-modal { width: min(720px, 92vw); max-height: 82vh; display: flex; flex-direction: column; }
.field-meta-tabs { display: flex; flex-wrap: wrap; gap: 6px; padding: 4px 16px 10px; }
.field-meta-body { overflow-y: auto; padding: 0 16px 12px; }
.field-meta-section h4 { margin: 10px 0 8px; font-size: 13px; }
.field-meta-row { padding: 8px 10px; margin-bottom: 6px; border: 1px solid var(--line); border-radius: 7px; font-size: 12px; line-height: 1.5; }
.field-meta-row.focus { border-color: var(--brand); background: var(--brand-soft); }
.field-meta-title { display: flex; align-items: center; gap: 8px; }
.field-meta-group { font-size: 11px; padding: 1px 6px; border-radius: 10px; background: var(--brand-soft); color: var(--brand); }
.field-meta-desc { color: var(--ink); }
.field-meta-desc em { color: var(--muted); font-style: normal; }
.field-meta-source { color: var(--muted); font-size: 11.5px; }
.field-meta-note { color: var(--err, #d93025); font-size: 11.5px; }
.works-unavailable { grid-column: 1 / -1; }
.unavailable-reason { font-size: 13px; font-weight: 500; color: var(--muted); line-height: 1.5; }
.table th, .table td { padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--line); }
.table th { color: var(--muted); font-weight: 500; }
.empty { color: var(--muted); font-size: 13px; padding: 16px 0; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { background: var(--brand-soft); color: var(--brand); padding: 5px 12px; border-radius: 16px; font-size: 12px; }
.job-list { display: flex; flex-direction: column; gap: 6px; }
.job-item { border: 1px solid var(--line); border-radius: 8px; padding: 6px 12px; }
.job-main { display: flex; align-items: center; gap: 10px; min-height: 28px; font-size: 13px; }
.job-actions { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }
.job-actions .icon-act { width: 26px; height: 24px; border-color: transparent; background: transparent; border-radius: 6px; }
.job-actions .icon-act:hover:not(:disabled) { border-color: var(--line); }
.job-error { color: var(--err); font-size: 12px; margin-top: 4px; padding-bottom: 2px; }
.setting-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 0; border-bottom: 1px solid var(--line); }
.setting-row:last-child { border-bottom: 0; }
.setting-row > div { display: flex; flex-direction: column; gap: 4px; }
.setting-row b { font-size: 14px; font-weight: 600; }
.setting-row span { font-size: 12px; color: var(--muted); }
.switch { width: 42px; height: 24px; border: 0; border-radius: 12px; background: var(--bar); padding: 3px; cursor: pointer; flex-shrink: 0; display: flex; align-items: center; transition: background-color .2s ease; }
.switch.on { background: var(--brand); }
.switch-knob { width: 18px; height: 18px; border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.2); transition: transform .2s var(--ease-side); }
.switch.on .switch-knob { transform: translateX(18px); }
.pace-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 8px; }
.pace-grid input { width: 100%; }
.account-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.account-tile { background: var(--surface); border-radius: 10px; padding: 16px 18px; min-height: 82px; display: flex; flex-direction: column; gap: 8px; }
.account-plat { font-size: 12px; color: var(--muted); }
.account-names { display: flex; flex-wrap: wrap; gap: 6px; }
.account-name { font-size: 15px; font-weight: 600; color: var(--ink); }
.account-none { font-size: 13px; color: var(--muted); }
.account-modal { width: 520px; max-width: 92vw; }
.account-form { display: flex; gap: 8px; margin-bottom: 14px; }
.account-form .ui-select, .account-form input { flex: 1; min-width: 0; }
.account-form .ui-select-trigger { height: 38px; font-size: 13px; }
.account-list { display: flex; flex-direction: column; gap: 8px; max-height: 45vh; overflow-y: auto; }
.account-list-item { display: flex; align-items: center; gap: 12px; background: var(--surface); border-radius: 8px; padding: 10px 12px; }
.account-list-item .account-name { flex: 1; }
.account-source { font-size: 11px; color: var(--muted); white-space: nowrap; }
.kv { display: flex; gap: 16px; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 13px; }
.kv span { color: var(--muted); min-width: 100px; }
.toast { position: fixed; bottom: 28px; right: 28px; background: var(--console-bg); color: #fff; padding: 12px 20px; border-radius: 8px; font-size: 13px; box-shadow: 0 8px 24px rgba(0,0,0,.18); z-index: 99; border-left: 3px solid var(--brand); }
.toast.ok { border-left-color: var(--ok); }
.toast.err { border-left-color: var(--err); }
.toast.warn { border-left-color: var(--warn); }
.fade-enter-active, .fade-leave-active { transition: opacity .3s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
body, .card, .topbar, .song-row, .play-item, .quick, input, select, .btn { transition: background-color .25s ease, color .25s ease, border-color .25s ease; }
/* 主题切换：仅临时对颜色相关属性做全页平滑过渡，保留侧栏折叠等既有布局过渡 */
html.theme-transition *, html.theme-transition *::before, html.theme-transition *::after {
  transition: var(--theme-colors);
}
html.theme-transition .sidebar { transition: width .34s var(--ease-side), var(--theme-colors); }
html.theme-transition .brand { transition: gap .34s var(--ease-side), var(--theme-colors); }
html.theme-transition .nav-item { transition: gap .34s var(--ease-side), var(--theme-colors); }
html.theme-transition .side-foot { transition: gap .34s var(--ease-side), var(--theme-colors); }
html.theme-transition .nav-groups { transition: padding .34s var(--ease-side); }
html.theme-transition .brand-title,
html.theme-transition .nav-item > span:not(.nav-icon),
html.theme-transition .side-foot span {
  transition: max-width .34s var(--ease-side), opacity .22s ease, padding .34s var(--ease-side), margin .34s var(--ease-side), var(--theme-colors);
}
html.theme-transition .switch-knob { transition: transform .2s var(--ease-side), var(--theme-colors); }
@media (prefers-reduced-motion: reduce) {
  html.theme-transition *, html.theme-transition *::before, html.theme-transition *::after { transition: none !important; }
}
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-thumb { background: var(--line); border-radius: 4px; }
::-webkit-scrollbar-thumb:hover { background: var(--muted); }
::-webkit-scrollbar-track { background: transparent; }
/* 无边框窗口隐形拉伸热区 */
.resize-handle { position: fixed; z-index: 60; }
.resize-n { top: 0; left: 10px; right: 10px; height: 6px; cursor: ns-resize; }
.resize-s { bottom: 0; left: 10px; right: 10px; height: 6px; cursor: ns-resize; }
.resize-e { right: 0; top: 10px; bottom: 10px; width: 6px; cursor: ew-resize; }
.resize-w { left: 0; top: 10px; bottom: 10px; width: 6px; cursor: ew-resize; }
.resize-nw, .resize-ne, .resize-sw, .resize-se { width: 12px; height: 12px; }
.resize-nw { top: 0; left: 0; cursor: nwse-resize; }
.resize-ne { top: 0; right: 0; cursor: nesw-resize; }
.resize-sw { bottom: 0; left: 0; cursor: nesw-resize; }
.resize-se { bottom: 0; right: 0; cursor: nwse-resize; }
/* 妙响平台上限提示 */
.quota-banner { border: 1px solid var(--warn); background: var(--warn-soft); }
.child-proc-banner { border-color: var(--err); background: var(--err-soft); }
.retry-batch-btn { padding: 5px 12px; font-size: 12px; }
.upload-reconnect-banner { margin-bottom: 12px; }
.quota-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; color: var(--warn); }
.quota-head svg { display: block; }
.quota-sub { font-size: 12px; color: var(--muted); }
.quota-err { margin: 8px 0 0; font-size: 12px; color: var(--ink); }
.quota-cols { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 12px; }
.quota-col-title { display: block; font-size: 12px; margin-bottom: 5px; }
.quota-col-title.ok { color: var(--ok); }
.quota-col-title.warn { color: var(--warn); }
.quota-list { font-size: 12px; line-height: 1.7; color: var(--nav-ink); max-height: 110px; overflow-y: auto; }

/* 创作模块：与全站卡片模块化风格统一 */
.creator-top, .creator-daily-panel, .creator-side, .creator-main, .creator-library {
  padding: 24px 28px; margin-bottom: 20px; border-radius: 14px;
}
.creator-top { padding: 16px 20px; margin-bottom: 14px; }
.creator-top .card-head { margin-bottom: 12px; }
.creator-daily-panel .card-head,
.creator-side .card-head, .creator-library .card-head { margin-bottom: 18px; }
.creator-pill { font-size: 11.5px; color: var(--muted); background: var(--surface); border-radius: 12px; padding: 3px 9px; white-space: nowrap; }
.creator-pill.on { color: var(--ok); background: var(--ok-soft); }
.creator-form { display: grid; grid-template-columns: 104px 92px 126px minmax(160px, 1.6fr) minmax(140px, 1.25fr) 128px 82px auto; gap: 10px; align-items: end; margin-bottom: 12px; }
.creator-field { display: flex; flex-direction: column; gap: 4px; font-size: 11.5px; color: var(--muted); min-width: 0; }
.model-sync-btn { display: inline-flex; align-items: center; gap: 3px; height: 18px; padding: 0 6px; margin-left: 4px; vertical-align: -2px; border: 1px solid var(--line); border-radius: 9px; background: var(--surface); color: var(--muted); font-size: 10.5px; cursor: pointer; transition: color .15s, border-color .15s, background-color .15s; }
.model-sync-btn:hover:not(:disabled) { color: var(--brand); border-color: var(--brand); background: var(--brand-soft); }
.model-sync-btn:disabled { opacity: .55; cursor: default; }
.await-model-row { display: flex; align-items: center; gap: 10px; margin-top: 10px; }
.await-model-row .ui-select { width: 220px; max-width: 48vw; }
.model-switch-note { margin-top: 6px; font-size: 11.5px; color: var(--muted); }
.creator-field input, .creator-field select { height: 32px; padding: 0 8px; font-size: 12.5px; border-radius: 7px; width: 100%; min-width: 0; }
.creator-check-cell { display: flex; align-items: center; gap: 6px; height: 32px; font-size: 12.5px; white-space: nowrap; color: var(--ink); cursor: pointer; }
.creator-check-cell input[type=checkbox]:disabled { opacity: .45; cursor: default; }
.stepper { display: flex; align-items: stretch; height: 32px; border: 1px solid var(--line); border-radius: 7px; overflow: hidden; background: var(--card); }
.stepper input[type=number] { flex: 1; width: 100%; min-width: 0; height: 100%; border: 0; border-radius: 0; background: transparent; text-align: center; padding: 0 2px; font-size: 12.5px; font-variant-numeric: tabular-nums; }
.stepper button { width: 26px; border: 0; background: var(--surface); color: var(--muted); cursor: pointer; font-size: 14px; line-height: 1; display: grid; place-items: center; padding: 0; }
.stepper button:hover:not(:disabled) { background: var(--brand-soft); color: var(--brand); }
.stepper button:disabled { opacity: .35; cursor: default; }
.creator-preset-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-top: 10px; border-top: 1px solid var(--line); }
.creator-preset-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; flex: 1; }
.creator-preset-label { font-size: 11.5px; color: var(--muted); flex-shrink: 0; }
.creator-preset-row .creator-platform-select.ui-select { width: 180px; max-width: 52vw; flex: 0 0 180px; }
.creator-preset-actions { display: flex; align-items: center; gap: 12px; margin-left: auto; }
.creator-form-note { font-size: 11.5px; color: var(--muted); white-space: nowrap; }
.creator-submit-btn { height: 32px; padding: 0 18px; font-size: 12.5px; flex-shrink: 0; }
.creator-workspace { display: grid; grid-template-columns: 340px minmax(0, 1fr); gap: 20px; align-items: stretch; margin-bottom: 20px; }
.creator-side, .creator-main { margin-bottom: 0; height: 500px; display: flex; flex-direction: column; overflow: hidden; }
.creator-side .card-head .card-meta { font-size: 11.5px; }
.creator-side .card-head, .creator-main .creator-detail-head { flex-shrink: 0; }
.creator-subhead { margin-bottom: 14px; }
.creator-side .card-title, .creator-main .card-title { font-size: 15px; }
.creator-history-row { display: flex; gap: 8px; margin-bottom: 12px; flex-shrink: 0; }
.creator-history-select { flex: 1; min-width: 0; }
.creator-history-select .ui-select-trigger { height: 34px; padding: 0 10px; font-size: 12.5px; border-radius: 8px; }
.creator-queue { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding-right: 3px; }
.creator-queue-item { padding: 12px 14px; border-radius: 10px; background: var(--surface); cursor: pointer; border: 1px solid transparent; }
.creator-queue-item:hover { background: var(--surface-hover); }
.creator-queue-item.active { background: var(--brand-soft); border-color: var(--brand); }
.creator-queue-line1 { display: flex; align-items: center; gap: 9px; font-size: 13.5px; }
.creator-queue-seq { font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.creator-queue-title { flex: 1; min-width: 0; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.creator-queue-line2 { display: flex; align-items: center; gap: 8px; margin-top: 6px; font-size: 11.5px; color: var(--muted); white-space: nowrap; }
.creator-queue-count { margin-left: auto; font-variant-numeric: tabular-nums; }
.creator-queue-bar { height: 4px; border-radius: 4px; background: var(--bar); margin-top: 8px; overflow: hidden; }
.creator-queue-bar i { display: block; height: 100%; background: var(--brand); border-radius: 4px; }
.creator-totals { flex-shrink: 0; display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--line); }
.creator-totals > div { background: var(--surface); border-radius: 9px; padding: 10px 12px; display: flex; flex-direction: column; gap: 3px; }
.creator-totals span { font-size: 11.5px; color: var(--muted); }
.creator-totals b { font-size: 19px; font-weight: 600; font-variant-numeric: tabular-nums; }
.creator-totals b.bad, .creator-stat-strip b.bad { color: var(--err); }
.creator-detail-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.creator-detail-title { font-size: 16px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.creator-detail-meta { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.creator-detail-right { display: flex; align-items: baseline; gap: 10px; flex-shrink: 0; }
.creator-detail-right span { font-size: 12px; color: var(--muted); }
.creator-detail-right b { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
.creator-main-scroll { flex: 1; min-height: 0; overflow-y: auto; padding-right: 4px; }
.creator-progress { height: 6px; background: var(--bar); border-radius: 5px; overflow: hidden; margin-bottom: 14px; }
.creator-progress i { display: block; height: 100%; background: var(--brand); border-radius: 5px; transition: width .35s ease; }
.creator-live { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.creator-steps-inline { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; flex: 1; min-width: 0; }
.cstep { display: inline-flex; align-items: center; gap: 6px; padding: 6px 10px; border-radius: 8px; background: var(--surface); font-size: 12px; color: var(--muted); white-space: nowrap; }
.cstep i { font-style: normal; width: 18px; height: 18px; border-radius: 50%; display: grid; place-items: center; font-size: 11px; border: 1px solid var(--muted); color: var(--muted); flex-shrink: 0; }
.cstep em { font-style: normal; opacity: .8; }
.cstep.done { color: var(--ok); background: var(--ok-soft); }
.cstep.done i { border-color: var(--ok); color: var(--ok); }
.cstep.active { color: var(--brand); background: var(--brand-soft); }
.cstep.active i { border-color: var(--brand); color: var(--brand); }
.cstep.failed { color: var(--err); background: var(--err-soft); }
.cstep.failed i { border-color: var(--err); color: var(--err); }
.creator-controls { display: flex; gap: 8px; flex-wrap: wrap; flex-shrink: 0; }
.creator-stat-strip { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 10px; padding: 12px 0; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); margin-bottom: 12px; }
.creator-stat-strip > div { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.creator-stat-strip span { font-size: 11.5px; color: var(--muted); }
.creator-stat-strip b { font-size: 16px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
.creator-stat-strip b.time { font-size: 12px; font-weight: 500; color: var(--muted); }
.creator-preview-hint { margin: 0 0 10px; }
.creator-section-label { font-size: 12px; font-weight: 600; color: var(--muted); letter-spacing: .02em; margin: 14px 0 8px; display: flex; align-items: center; gap: 6px; }
.creator-section-label span { font-weight: 500; opacity: .8; }
.creator-section-label .btn { margin-left: auto; }
.creator-track-table { display: flex; flex-direction: column; }
.creator-track-head, .creator-track-row { display: grid; grid-template-columns: 40px minmax(0, 1fr) 96px 60px auto; align-items: center; gap: 12px; }
.creator-track-head { font-size: 11.5px; color: var(--muted); padding: 6px 8px 8px; border-bottom: 1px solid var(--line); }
.creator-track-row { padding: 10px 8px; border-bottom: 1px solid var(--line); font-size: 13px; }
.creator-track-row:last-child { border-bottom: 0; }
.creator-track-row:hover { background: var(--surface); }
.tr-id { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.tr-info { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.tr-info b { font-size: 14px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tr-info span { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tr-error { font-style: normal; font-size: 11.5px; color: var(--err); white-space: normal; }
.tr-state { font-size: 12px; color: var(--muted); white-space: nowrap; }
.tr-state.exported { color: var(--ok); }
.tr-state.failed { color: var(--err); }
.tr-state.submitting, .tr-state.generating, .tr-state.exporting, .tr-state.planning { color: var(--brand); }
.tr-dur { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.tr-actions { display: flex; gap: 6px; justify-content: flex-end; flex-shrink: 0; }
.creator-export-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; }
.creator-export-card { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 10px; background: var(--surface); min-width: 0; }
.creator-export-card:hover { background: var(--surface-hover); }
.ce-actions { display: flex; gap: 6px; flex-shrink: 0; }
.ce-cover { position: relative; width: 56px; height: 56px; border-radius: 8px; overflow: hidden; background: var(--placeholder); flex-shrink: 0; display: grid; place-items: center; color: var(--muted); font-size: 10px; cursor: pointer; }
.ce-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.ce-play { position: absolute; inset: 0; display: grid; place-items: center; background: rgba(0, 0, 0, .38); color: #fff; font-size: 14px; font-style: normal; opacity: 0; transition: opacity .15s ease; }
.ce-cover:hover .ce-play { opacity: 1; }
.ce-info { min-width: 0; display: flex; flex-direction: column; gap: 3px; flex: 1; }
.ce-info b { font-size: 13.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ce-info span { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.creator-logs { margin-top: 12px; font-size: 12px; color: var(--muted); }
.creator-logs summary { cursor: pointer; user-select: none; }
.creator-logs .logbox { max-height: 180px; margin-top: 8px; padding: 10px 12px; font-size: 12px; }
/* 定稿曲库：与歌曲模块对应的完整制作详情入口 */
.creator-daily-panel .sel-count { color: var(--brand); font-weight: 600; font-variant-numeric: tabular-nums; }
.creator-daily-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 10px; max-height: 320px; overflow-y: auto; padding-right: 3px; }
.daily-song-card { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); cursor: pointer; min-width: 0; transition: border-color .15s ease, background-color .15s ease; }
.daily-song-card:hover { border-color: var(--brand); }
.daily-song-card.selected { background: var(--brand-soft); border-color: var(--brand); }
.dsc-check { width: 22px; height: 22px; border-radius: 50%; border: 1px solid var(--muted); color: var(--muted); font-size: 11px; display: grid; place-items: center; flex-shrink: 0; font-variant-numeric: tabular-nums; }
.daily-song-card.selected .dsc-check { background: var(--brand); border-color: var(--brand); color: #fff; font-weight: 600; }
.dsc-info { min-width: 0; display: flex; flex-direction: column; gap: 2px; flex: 1; }
.dsc-info b { font-size: 13.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dsc-info span { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dsc-tag { font-style: normal; font-size: 10.5px; color: var(--warn); background: var(--warn-soft); border-radius: 5px; padding: 2px 6px; flex-shrink: 0; }
.dsc-act { height: 26px; padding: 0 9px; border: 1px solid var(--line); border-radius: 6px; background: var(--card); color: var(--muted); font-size: 11.5px; cursor: pointer; flex-shrink: 0; white-space: nowrap; }
.dsc-act:hover { border-color: var(--brand); color: var(--brand); }
.creator-daily-hint { margin-top: 10px; font-size: 12px; }
/* 创作成品库 */
.creator-library { margin-bottom: 0; }
.creator-library-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 10px; max-height: 280px; overflow-y: auto; padding-right: 3px; }
.lib-song-card { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 10px; background: var(--surface); border: 1px solid transparent; cursor: pointer; min-width: 0; }
.lib-song-card:hover { background: var(--surface-hover); }
.lib-song-card.playing { border-color: var(--brand); background: var(--brand-soft); }
.lsc-cover { position: relative; width: 52px; height: 52px; border-radius: 8px; overflow: hidden; background: var(--placeholder); flex-shrink: 0; display: grid; place-items: center; color: var(--muted); font-size: 10px; }
.lsc-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.lsc-play { position: absolute; inset: 0; display: grid; place-items: center; background: rgba(0, 0, 0, .35); color: #fff; font-size: 13px; font-style: normal; opacity: 0; transition: opacity .15s ease; }
.lib-song-card:hover .lsc-play, .lib-song-card.playing .lsc-play { opacity: 1; }
.lsc-info { min-width: 0; display: flex; flex-direction: column; gap: 3px; flex: 1; }
.lsc-info b { font-size: 13.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lsc-info span { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lsc-del { opacity: 0; transition: opacity .15s ease; }
.lib-song-card:hover .lsc-del { opacity: 1; }
/* 右侧完整播放器抽屉：与卡片模块化 / iOS 线性图标风格统一 */
.player-drawer { position: fixed; top: 44px; right: 0; bottom: 0; width: 384px; max-width: 94vw; z-index: 29; background: var(--card); border-left: 1px solid var(--line); box-shadow: -16px 0 44px rgba(0, 0, 0, .16); display: flex; flex-direction: column; }
.cpd-head { flex-shrink: 0; display: flex; align-items: center; justify-content: space-between; height: 52px; padding: 0 16px 0 20px; border-bottom: 1px solid var(--line); }
.cpd-head-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
.cpd-title { font-size: 15px; font-weight: 600; }
.cpd-count { font-size: 11px; color: var(--muted); background: var(--surface); padding: 3px 9px; border-radius: 10px; font-variant-numeric: tabular-nums; }
.cpd-body { flex: 1; min-height: 0; overflow-y: auto; padding: 18px 20px 22px; display: flex; flex-direction: column; gap: 16px; }
.cpd-cover-wrap { position: relative; flex-shrink: 0; }
.cpd-cover { width: 100%; aspect-ratio: 1 / 1; max-height: 216px; border-radius: 14px; overflow: hidden; background: var(--placeholder); border: 1px solid var(--line); display: grid; place-items: center; color: var(--muted); font-size: 28px; box-shadow: 0 8px 24px rgba(0, 0, 0, .10); }
.cpd-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.cpd-live-badge { position: absolute; left: 12px; bottom: 12px; display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 12px; font-size: 11px; font-weight: 600; color: var(--ink); background: var(--card); border: 1px solid var(--line); box-shadow: 0 2px 8px rgba(0, 0, 0, .12); }
.cpd-live-badge i { width: 6px; height: 6px; border-radius: 50%; background: var(--ok); }
.cpd-meta { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.cpd-song-title { font-size: 17px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cpd-song-sub { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cpd-console { background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 14px 16px 12px; display: flex; flex-direction: column; gap: 12px; }
.cpd-progress { display: flex; flex-direction: column; gap: 6px; }
.player-range { -webkit-appearance: none; appearance: none; width: 100%; height: 4px; border-radius: 4px; background: var(--bar); outline: none; cursor: pointer; padding: 0; border: 0; accent-color: var(--brand); }
.player-range::-webkit-slider-thumb { -webkit-appearance: none; appearance: none; width: 12px; height: 12px; border-radius: 50%; background: var(--brand); border: 2px solid var(--card); box-shadow: 0 1px 4px rgba(0, 0, 0, .22); cursor: pointer; }
.player-range::-moz-range-thumb { width: 12px; height: 12px; border-radius: 50%; background: var(--brand); border: 2px solid var(--card); cursor: pointer; }
.player-range.vol { width: 100%; flex: 1; max-width: 120px; }
.cpd-time { display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; }
.cpd-controls { display: flex; align-items: center; justify-content: center; gap: 10px; }
.cpd-icon-btn { width: 36px; height: 36px; border: 0; border-radius: 10px; background: transparent; color: var(--nav-ink); cursor: pointer; display: grid; place-items: center; transition: background-color .15s ease, color .15s ease; }
.cpd-icon-btn:hover { background: var(--surface-hover); color: var(--ink); }
.cpd-icon-btn.on { background: var(--brand-soft); color: var(--brand); }
.cpd-play-btn { width: 46px; height: 46px; border-radius: 50%; border: 0; background: var(--brand); color: #fff; cursor: pointer; display: grid; place-items: center; flex-shrink: 0; box-shadow: 0 4px 14px rgba(47, 111, 235, .28); transition: transform .15s ease, filter .15s ease; }
.cpd-play-btn:hover { filter: brightness(1.08); transform: scale(1.04); }
.cpd-play-btn svg { display: block; }
.cpd-extras { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding-top: 8px; border-top: 1px solid var(--line); }
.cpd-extra { display: flex; align-items: center; gap: 8px; flex: 1; min-width: 0; }
.cpd-mini-btn { width: 26px; height: 26px; border: 0; border-radius: 7px; background: transparent; color: var(--muted); cursor: pointer; display: grid; place-items: center; flex-shrink: 0; }
.cpd-mini-btn:hover { color: var(--brand); background: var(--brand-soft); }
.cpd-speed { display: flex; align-items: center; gap: 8px; font-size: 11.5px; color: var(--muted); white-space: nowrap; }
.cpd-speed .ui-select { width: auto; min-width: 72px; }
.cpd-speed .ui-select-trigger { height: 26px; padding: 0 8px; font-size: 11.5px; border-radius: 7px; }
.cpd-tabs { align-self: flex-start; flex-shrink: 0; }
.cpd-lyrics { flex: 1; min-height: 170px; max-height: 320px; overflow-y: auto; display: flex; flex-direction: column; gap: 4px; padding: 2px; scroll-behavior: smooth; }
.cpd-lyric-line { font-size: 13px; line-height: 1.6; color: var(--muted); padding: 5px 10px; border-radius: 8px; transition: background-color .15s ease, color .15s ease; }
.cpd-lyric-line.clickable { cursor: pointer; }
.cpd-lyric-line.clickable:hover { color: var(--ink); background: var(--surface); }
.cpd-lyric-line.active { color: var(--brand); font-weight: 600; background: var(--brand-soft); }
.cpd-lyric-empty { color: var(--muted); font-size: 12px; padding: 20px 0; text-align: center; }
.cpd-playlist { flex: 1; min-height: 170px; max-height: 320px; overflow-y: auto; display: flex; flex-direction: column; gap: 4px; }
.cpd-list-item { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 9px; cursor: pointer; font-size: 12px; min-width: 0; }
.cpd-list-item:hover { background: var(--surface); }
.cpd-list-item.active { background: var(--brand-soft); color: var(--brand); }
.cpd-list-idx { font-size: 11px; color: var(--muted); min-width: 18px; font-variant-numeric: tabular-nums; }
.cpd-list-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.cpd-list-info b { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cpd-list-info span { font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cpd-list-dur { font-size: 10.5px; color: var(--brand); flex-shrink: 0; }
.creator-empty { min-height: 260px; display: flex; flex-direction: column; justify-content: center; gap: 14px; }
.creator-empty-title { font-size: 17px; font-weight: 600; }
.creator-empty-steps { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 12px; font-size: 13px; color: var(--muted); line-height: 1.7; }
.creator-empty-steps b { display: block; color: var(--ink); font-size: 14px; font-weight: 600; }
.creator-empty-tips { display: flex; flex-wrap: wrap; gap: 10px; }
.creator-empty-tips span { font-size: 12px; color: var(--muted); background: var(--surface); border-radius: 8px; padding: 6px 12px; }
/* 创作弹窗：与全站弹窗体系一致 */
.creator-settings-modal { width: 680px; max-width: 92vw; }
.creator-settings-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px 18px; margin: 18px 0 8px; }
.creator-settings-grid input:not([type=checkbox]) { width: 100%; height: 38px; padding: 0 12px; font-size: 13px; border-radius: 8px; }
.creator-settings-grid .ui-select { width: 100%; }
.creator-settings-grid .ui-select-trigger { width: 100%; height: 38px; padding: 0 12px; font-size: 13px; border-radius: 8px; }
.creator-settings-grid .stepper { width: 100%; height: 38px; }
.creator-api-detect { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); padding: 10px 12px; background: var(--surface); border-radius: 8px; min-width: 0; }
.creator-api-detect b { font-size: 14px; color: var(--ink); font-weight: 600; }
.creator-api-detect em { font-style: normal; font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.creator-headless { grid-column: 1 / -1; display: flex; align-items: center; gap: 10px; width: 100%; padding: 12px 14px; background: var(--surface); border-radius: 8px; cursor: pointer; font-size: 13px; }
.creator-headless input[type=checkbox] { width: 15px; height: 15px; flex-shrink: 0; }
.creator-headless > span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.creator-headless b { font-size: 13px; font-weight: 600; color: var(--ink); }
.creator-headless em { font-style: normal; font-size: 11.5px; color: var(--muted); }
.creator-settings-foot { align-items: center; margin-top: 18px; }
.creator-edit-modal { width: 720px; max-width: 94vw; display: flex; flex-direction: column; max-height: 88vh; }
.creator-edit-body { display: flex; flex-direction: column; gap: 16px; margin-top: 18px; overflow-y: auto; }
.creator-edit-body input, .creator-edit-body textarea { width: 100%; }
.btn.tiny { padding: 5px 12px; font-size: 12px; border-radius: 8px; line-height: 1.5; white-space: nowrap; flex-shrink: 0; }
.btn.tiny.ghost { background: transparent; border-color: transparent; color: var(--muted); }
.btn.tiny.ghost:hover:not(:disabled) { color: var(--brand); background: var(--brand-soft); }
.btn:disabled { opacity: .45; cursor: not-allowed; }
.btn:disabled:hover { border-color: var(--line); }
.btn.primary:disabled:hover { border-color: var(--brand); }
input[type=number] { -moz-appearance: textfield; appearance: textfield; }
input[type=number]::-webkit-inner-spin-button, input[type=number]::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
@media (max-width: 1280px) {
  .creator-form { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px 12px; }
  .creator-workspace { grid-template-columns: 320px minmax(0, 1fr); }
}
/* 批量上传设置卡片：统一标签列宽、控件高度与间距 */
.upload-form { display: flex; flex-direction: column; gap: 12px; }
.upload-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin: 0; }
.upload-row .upload-label { min-width: 64px; font-size: 13px; color: var(--muted); flex-shrink: 0; }
.upload-row .upload-sub { font-size: 13px; color: var(--muted); flex-shrink: 0; margin-left: 4px; }
.upload-row .ui-select { flex: 0 0 220px; width: 220px; }
.upload-row .ui-select-trigger { height: 38px; padding: 0 12px; font-size: 13px; }
.upload-row .btn { height: 38px; padding: 0 14px; margin: 0; font-size: 13px; }
.upload-row .btn.tiny { height: 32px; font-size: 12px; }
.upload-row input[type="number"] { width: 76px; height: 38px; padding: 0 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--card); color: var(--ink); font-size: 13px; }
.upload-row .tip-wrap { margin-left: 2px; }
.upload-actions { margin-top: 2px; }
.upload-actions .btn:disabled { opacity: .6; }
/* 批量上传设置卡片头部：能力条与平台下拉紧邻标题右侧，窄屏时整体换行不挤压标题 */
.upload-card-head { flex-wrap: wrap; }
.upload-card-head .card-title { flex-shrink: 0; white-space: nowrap; }
.upload-card-head .head-actions { flex: 1 1 auto; justify-content: flex-end; flex-wrap: wrap; min-width: 0; gap: 8px 10px; }
.upload-card-head .head-actions .cap-strip { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; margin-top: 0; }
.upload-card-head .head-actions .cap-pill { padding: 4px 8px; font-size: 11.5px; white-space: nowrap; }
.upload-card-head .head-actions .head-select { flex: 0 0 168px; }
.folder-path-input { width: 100%; height: 38px; padding: 0 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--card); color: var(--ink); font-size: 13px; margin: 4px 0 14px; }
@media (max-width: 980px) {
  .creator-workspace { grid-template-columns: 1fr; }
  .creator-side, .creator-main { height: auto; max-height: 560px; }
  .creator-form { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .creator-stat-strip { grid-template-columns: repeat(4, 1fr); }
}

@media (max-width: 1100px) { .play-grid, .quick-grid { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 640px) { .upload-duo { grid-template-columns: 1fr; } }
@media (max-width: 720px) { .sidebar { width: 64px; } .brand, .nav-item, .side-foot { gap: 0; } .nav-groups { padding: 8px 10px; } .brand-title, .nav-item > span:not(.nav-icon), .side-foot span { max-width: 0; opacity: 0; padding: 0; margin-left: 0; } .play-grid, .quick-grid { grid-template-columns: 1fr; } .song-row { flex-wrap: wrap; } .song-actions { width: 100%; } }
</style>
