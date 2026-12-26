/**
 * 工作台平台账号登录：打开对应平台登录页，由用户自行登录。
 * 登录成功后自动识别昵称并持久保存登录态（state.json + cookie.txt），
 * 下次登录/刷新登录态会自动复用，无需重复扫码。
 * 输出单行 JSON：{"ok":true,"name":"...","platform":"..."}，不依赖 stdin 回车。
 */
import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright';
import { saveStorageState, USER_AGENT } from '../core/browser.js';
import { loadPlatform } from '../core/platform.js';
import { attachNameListener, pickName } from './user_identify.js';

async function saveState(context) {
  if (!authDir) return;
  fs.mkdirSync(path.dirname(stateFile), { recursive: true });
  await context.storageState({ path: stateFile });
  const cookies = await context.cookies();
  const pairs = [...new Map(cookies.map(c => [c.name, c.value])).entries()].map(([k, v]) => `${k}=${v}`);
  fs.writeFileSync(cookieFile, pairs.join('; ') + '\n', 'utf-8');
}

const PLATFORM_URLS = {
  fanqie: 'https://www.novelfm.com/creator/dashboard/register',
  qishui: 'https://music.douyin.com/studio',
  migu: 'https://poke.migu.cn/#/videoHome',
  tencent: 'https://y.tencentmusic.com/#/home',
};

const PLATFORM_LABELS = {
  fanqie: '番茄',
  qishui: '汽水',
  migu: '咪咕',
  tencent: '腾讯',
};

const platformId = process.argv[2] || 'fanqie';
const url = PLATFORM_URLS[platformId];
const label = PLATFORM_LABELS[platformId] || platformId;
const authDir = process.env.MW_AUTH_DIR || '';
const stateFile = authDir ? path.join(authDir, platformId, 'state.json') : '';
const cookieFile = authDir ? path.join(authDir, platformId, 'cookie.txt') : '';
const msTokenFile = authDir ? path.join(authDir, platformId, 'msToken.txt') : '';

// 汽水平台独立捕获 msToken：仅原子写单行纯 token 至 msToken.txt；不打印、不写 state.json/cookie.txt
function attachMsTokenCapture(context, platformId, authDir) {
  if (platformId !== 'qishui' || !authDir) return;
  const target = path.join(authDir, platformId, 'msToken.txt');
  let lastToken = '';
  context.on('request', (req) => {
    try {
      const u = new URL(req.url());
      if (u.hostname !== 'music.douyin.com') return;
      const token = (u.searchParams.get('msToken') || '').trim();
      if (!token || token === lastToken || /[\r\n\0]/.test(token)) return;
      fs.mkdirSync(path.dirname(target), { recursive: true });
      const tmp = `${target}.tmp.${process.pid}`;
      fs.writeFileSync(tmp, token + '\n', 'utf-8');
      fs.renameSync(tmp, target);
      lastToken = token;
    } catch (e) {}
  });
}

let browser;
let server;
let pidFile = '';
try {
  if (!url) throw new Error(`平台「${platformId}」暂未配置登录入口`);
  let platform = null;
  if (platformId === 'fanqie') platform = loadPlatform('fanqie');

  const restored = !!(stateFile && fs.existsSync(stateFile));
  console.log(`[login] 正在打开 ${label}${restored ? '（已载入上次登录态）' : '登录页'}，请在浏览器中完成登录…`);

  // launchServer 可拿到浏览器真实 PID：任务被取消时由工作台回收孤儿窗口
  server = await chromium.launchServer({ headless: false, channel: 'msedge' });
  pidFile = process.env.MW_LOGIN_PID_FILE || '';
  const pid = server.process()?.pid;
  if (pidFile && pid) { try { fs.writeFileSync(pidFile, String(pid)); } catch (e) {} }
  browser = await chromium.connect(server.wsEndpoint());
  const ctxOptions = {
    viewport: { width: 1440, height: 900 },
    userAgent: USER_AGENT,
  };
  if (restored) ctxOptions.storageState = stateFile;
  const context = await browser.newContext(ctxOptions);
  attachMsTokenCapture(context, platformId, authDir);
  const page = await context.newPage();

  let stateSaved = false;
  const flushOnClose = () => { saveState(context).then(() => { stateSaved = true; }).catch(() => {}); };
  page.on('close', flushOnClose);
  browser.on('disconnected', flushOnClose);

  let name = '';
  attachNameListener(page, platformId, (n) => { if (!name) name = n; });

  await page.goto(url, {
    waitUntil: 'domcontentloaded',
    timeout: 60000,
  }).catch(() => {});

  let lastSave = 0;
  const SAVE_INTERVAL = 20000;  // 每 20 秒落盘一次；识别成功或关闭浏览器时也会立即保存
  for (let i = 0; i < 180 && !name; i++) {
    await page.waitForTimeout(500);
    if (Date.now() - lastSave >= SAVE_INTERVAL) {
      try {
        await saveState(context);
        lastSave = Date.now();
        if (!stateSaved) {
          stateSaved = true;
          console.log(`[login] 登录态已自动保存，下次无需重复登录：${label}`);
        }
      } catch (e) {}
    }
    if (platformId === 'qishui' && i % 10 === 9) {
      try {
        const info = await page.evaluate(async () => {
          const r = await fetch('/studio_api/user/info', { credentials: 'include' });
          return await r.json();
        });
        if (info?.baseResp?.errorCode === 0) {
          const n = pickName(info.data || {});
          if (n) name = n;
        }
      } catch (e) {}
    }
  }

  if (name) {
    await saveState(context);
    if (platform) await saveStorageState(context, platform);
    console.log(`[login] 登录态已保存，下次自动记住：${label}`);
    console.log(`=== 登录成功：${name} ===`);
    console.log(JSON.stringify({ ok: true, name, platform: platformId }));
  } else {
    console.log(`[login] 已保存登录态但暂未识别到 ${label} 昵称，下次刷新会自动识别`);
    console.log(JSON.stringify({ ok: stateSaved, name: '', platform: platformId }));
  }
} catch (e) {
  console.log(`[login] 失败：${e.message}`);
  console.log(JSON.stringify({ ok: false, name: '', platform: platformId, error: e.message }));
} finally {
  if (browser) await browser.close().catch(() => {});
  if (server) await server.close().catch(() => {});
  if (pidFile) { try { fs.unlinkSync(pidFile); } catch (e) {} }
}
