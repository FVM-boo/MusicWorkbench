/**
 * 平台登录用户昵称识别（登录与刷新登录态共用）。
 * 仅从用户信息类响应提取昵称，并排除错误码响应，避免把 session_expired 当成用户名。
 */
const USER_HINT = /user|profile|artist|account|passport|self|me\b|login/i;

export function pickName(obj, depth = 0) {
  if (!obj || typeof obj !== 'object' || depth > 4) return '';
  if (obj.error_code || (obj.error_name && obj.error_name !== 'success')) return '';
  if (obj.baseResp && obj.baseResp.errorCode !== 0) return '';
  for (const key of ['artist_info', 'user_info', 'userInfo', 'user', 'profile', 'account']) {
    if (obj[key] && typeof obj[key] === 'object') {
      const n = pickName(obj[key], depth + 1);
      if (n) return n;
    }
  }
  for (const key of ['name', 'nickname', 'nickName', 'NickName', 'nick_name', 'userName', 'user_name', 'screen_name']) {
    const v = obj[key];
    if (typeof v === 'string') {
      const s = v.trim();
      if (s && s.length <= 40 && !s.includes('http') && !s.includes('/')) return s;
    }
  }
  return '';
}

export function attachNameListener(page, platformId, onName) {
  page.on('response', async (resp) => {
    const respUrl = resp.url();
    if (!USER_HINT.test(respUrl)) return;
    try {
      const j = JSON.parse(await resp.text());
      if (platformId === 'fanqie' && respUrl.includes('get_self_origin_artist')) {
        const info = j?.data?.artist_info || {};
        const n = (info.name || info.brief_introduction || '').trim();
        if (n) { onName(n); return; }
      }
      if (platformId === 'qishui' && respUrl.includes('/studio_api/user/info')) {
        if (j?.baseResp?.errorCode === 0) {
          const n = pickName(j.data || {});
          if (n) { onName(n); return; }
        }
      }
      const found = pickName(j);
      if (found) onName(found);
    } catch (e) {}
  });
}
