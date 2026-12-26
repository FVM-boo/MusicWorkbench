/**
 * 探测当前登录用户昵称（支持四平台），输出单行 JSON：{"name":"..."}
 * 登录态优先取工作台持久保存的 data/auth/<platform>/state.json，
 * 番茄兼容原采集器 config/cookie.txt 与 storage-state.json。
 */
import fs from 'node:fs';
import path from 'node:path';
import { launchBrowser, loadCookies, USER_AGENT } from '../core/browser.js';
import { loadPlatform } from '../core/platform.js';
import { attachNameListener, pickName } from './user_identify.js';

const PLATFORM_URLS = {
  fanqie: 'https://www.novelfm.com/creator/music/dataCenter',
  qishui: 'https://music.douyin.com/studio',
  migu: 'https://poke.migu.cn/#/videoHome',
  tencent: 'https://y.tencentmusic.com/#/home',
};

const platformId = process.argv[2] || 'fanqie';
const authDir = process.env.MW_AUTH_DIR || '';
const savedState = authDir ? path.join(authDir, platformId, 'state.json') : '';
let browser;
try {
  const url = PLATFORM_URLS[platformId];
  if (!url) throw new Error(`未知平台：${platformId}`);
  let platform = null;
  let statePath = '';
  if (platformId === 'fanqie') {
    platform = loadPlatform('fanqie');
    statePath = fs.existsSync(platform.stateFile) ? platform.stateFile : '';
  }
  if (!statePath && fs.existsSync(savedState)) statePath = savedState;
  const hasCookie = platform && fs.existsSync(platform.cookieFile);
  if (!statePath && !hasCookie) {
    console.log(JSON.stringify({ name: '' }));
    process.exit(0);
  }
  browser = await launchBrowser();
  const options = { viewport: { width: 1440, height: 900 }, userAgent: USER_AGENT };
  if (statePath) options.storageState = statePath;
  const context = await browser.newContext(options);
  if (!statePath && platform && hasCookie) await context.addCookies(loadCookies(platform));
  const page = await context.newPage();
  let name = '';
  attachNameListener(page, platformId, (n) => { if (!name) name = n; });
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
  for (let i = 0; i < 20 && !name; i++) {
    await page.waitForTimeout(400);
    if (platformId === 'qishui' && i % 5 === 4) {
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
  console.log(JSON.stringify({ name }));
} catch (e) {
  console.log(JSON.stringify({ name: '', error: e.message }));
} finally {
  if (browser) await browser.close().catch(() => {});
}
