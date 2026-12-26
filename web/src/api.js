// 统一 API 客户端
async function request(path, options = {}) {
  const { method = 'GET', body } = options
  const init = { method, headers: {} }
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(body)
  }
  const resp = await fetch(path, init)
  let data
  try { data = await resp.json() } catch { data = { detail: await resp.text() } }
  if (!resp.ok) throw new Error(data.detail || `请求失败 ${resp.status}`)
  return data
}

export const api = {
  health: () => request('/api/health'),
  settings: () => request('/api/settings'),
  saveSettings: (body) => request('/api/settings', { method: 'PUT', body }),
  saveTheme: (theme) => request('/api/settings', { method: 'PUT', body: { theme } }),
  openLogs: () => request('/api/system/open-logs', { method: 'POST', body: {} }),

  accounts: () => request('/api/accounts'),
  loginAccount: (body) => request('/api/accounts/login', { method: 'POST', body }),
  deleteAccountHistory: (platform, name) => request(
    `/api/accounts/history?platform=${encodeURIComponent(platform)}&name=${encodeURIComponent(name)}`,
    { method: 'DELETE' },
  ),
  detectAccounts: () => request('/api/accounts/detect', { method: 'POST', body: {} }),

  platformList: () => request('/api/collector/platforms'),
  collectorFetch: (platform, user = '') => request('/api/collector/fetch', { method: 'POST', body: { platform, user } }),
  collectorLogin: (platform = 'fanqie') => request('/api/collector/login', { method: 'POST', body: { platform } }),
  collectorReport: (platform) => request(`/api/collector/report${platform ? '?platform=' + encodeURIComponent(platform) : ''}`),

  pipelineRun: (command, args) => request('/api/pipeline/run', { method: 'POST', body: { command, args } }),
  exportFolders: () => request('/api/pipeline/exports'),
  dailyTracks: () => request('/api/daily-tracks'),
  classifyDailyTracks: (force = false) => request('/api/daily-tracks/classify', { method: 'POST', body: { force } }),
  deleteDailyTracks: (ids) => request('/api/daily-tracks', { method: 'DELETE', body: { ids } }),
  saveDailySettings: (body) => request('/api/daily-tracks/settings', { method: 'PUT', body }),
  saveDailyTrack: (id, body) => request(`/api/daily-tracks/${encodeURIComponent(id)}`, { method: 'PUT', body }),

  uploaderFolders: () => request('/api/uploader/folders'),
  uploaderPlatforms: () => request('/api/uploader/platforms'),
  tencentUploadConfig: () => request('/api/uploader/tencent/config'),
  saveTencentUploadConfig: (body) => request('/api/uploader/tencent/config', { method: 'PUT', body }),
  uploaderList: (body) => request('/api/uploader/list', { method: 'POST', body: typeof body === 'string' ? { folder: body } : body }),
  uploaderUpload: (body) => request('/api/uploader/upload', { method: 'POST', body }),
  uploaderSession: () => request('/api/uploader/session'),
  uploaderReconnect: () => request('/api/uploader/reconnect', { method: 'POST', body: {} }),
  uploaderLogin: (platform = 'fanqie', switchAccount = false) =>
    request('/api/uploader/login', { method: 'POST', body: { platform, switch: switchAccount } }),
  uploaderPause: (paused) => request('/api/uploader/pause', { method: 'POST', body: { paused } }),
  uploaderPauseState: () => request('/api/uploader/pause'),
  uploaderForeground: () => request('/api/uploader/foreground', { method: 'POST', body: {} }),
  uploaderBackground: () => request('/api/uploader/background', { method: 'POST', body: {} }),
  uploaderClose: () => request('/api/uploader/close', { method: 'POST', body: {} }),
  uploaderLogin: (switchAccount) => request('/api/uploader/login', { method: 'POST', body: { switch: switchAccount } }),
  inspectUploadFolder: (platform, folder) =>
    request('/api/uploader/inspect-folder', { method: 'POST', body: { platform, folder } }),

  jobs: (module) => request(`/api/jobs?limit=1000${module ? '&module=' + module : ''}`),
  job: (id) => request(`/api/jobs/${id}`),
  jobLog: (id) => request(`/api/jobs/${id}/log`),
  cancelJob: (id) => request(`/api/jobs/${id}/cancel`, { method: 'POST', body: {} }),
  deleteJob: (id) => request(`/api/jobs/${id}`, { method: 'DELETE' }),
  clearJobs: () => request('/api/jobs', { method: 'DELETE' }),

  overview: () => request('/api/dashboard/overview'),
  trend: (platform) => request(`/api/dashboard/trend${platform ? '?platform=' + encodeURIComponent(platform) : ''}`),
  playback: (platform) => request(`/api/dashboard/playback${platform ? '?platform=' + encodeURIComponent(platform) : ''}`),
  worksStatus: (platform) => request(`/api/dashboard/works-status${platform ? '?platform=' + encodeURIComponent(platform) : ''}`),

  libraryDays: () => request('/api/library/days'),
  addLibrarySongs: (body) => request('/api/library/songs', { method: 'POST', body }),
  librarySongs: (date, offset = 0, limit = 12) =>
    request(`/api/library/songs?date=${encodeURIComponent(date)}&offset=${offset}&limit=${limit}`),
  deleteLibrarySong: (date, seq, title = '') =>
    request('/api/library/songs', { method: 'DELETE', body: { date, seq, title } }),
  searchMusic: (q, dir) =>
    request(`/api/library/search-music?q=${encodeURIComponent(q)}${dir ? '&dir=' + encodeURIComponent(dir) : ''}`),

  // ---- 创作 ----
  creatorOptions: () => request('/api/creator/options'),
  creatorModels: (refresh = false) => request(`/api/creator/models${refresh ? '?refresh=1' : ''}`),
  creatorResetModelQuota: (model = '') =>
    request('/api/creator/models/reset-quota', { method: 'POST', body: model ? { model } : {} }),
  creatorSwitchModel: (id, model, allowExhausted = false) =>
    request(`/api/creator/batches/${encodeURIComponent(id)}/switch-model`,
      { method: 'POST', body: { model, allow_exhausted: allowExhausted } }),
  creatorDailyTracks: () => request('/api/creator/daily-tracks'),
  creatorStatus: (force = false) => request(`/api/creator/status${force ? '?force=1' : ''}`),
  creatorSettings: () => request('/api/creator/settings'),
  saveCreatorSettings: (body) => request('/api/creator/settings', { method: 'PUT', body }),
  testCreatorDeepseek: () => request('/api/creator/settings/test-deepseek', { method: 'POST', body: {} }),
  creatorBatches: () => request('/api/creator/batches'),
  createCreatorBatch: (body) => request('/api/creator/batches', { method: 'POST', body }),
  deleteCreatorBatch: (id) => request(`/api/creator/batches/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  clearCreatorFinished: () => request('/api/creator/batches', { method: 'DELETE' }),
  creatorPause: (id) => request(`/api/creator/batches/${encodeURIComponent(id)}/pause`, { method: 'POST', body: {} }),
  creatorResume: (id) => request(`/api/creator/batches/${encodeURIComponent(id)}/resume`, { method: 'POST', body: {} }),
  creatorStop: (id) => request(`/api/creator/batches/${encodeURIComponent(id)}/stop`, { method: 'POST', body: {} }),
  creatorConfirm: (id) => request(`/api/creator/batches/${encodeURIComponent(id)}/confirm`, { method: 'POST', body: {} }),
  creatorRetry: (id) => request(`/api/creator/batches/${encodeURIComponent(id)}/retry`, { method: 'POST', body: {} }),
  updateCreatorTrack: (id, index, body) =>
    request(`/api/creator/batches/${encodeURIComponent(id)}/tracks/${index}`, { method: 'PUT', body }),
  creatorExportReport: (id) => request(`/api/creator/batches/${encodeURIComponent(id)}/export-report`, { method: 'POST', body: {} }),
  deleteCreatorLibrarySong: (batchId, index) =>
    request('/api/creator/library-song', { method: 'DELETE', body: { batch_id: batchId, index } }),
}
