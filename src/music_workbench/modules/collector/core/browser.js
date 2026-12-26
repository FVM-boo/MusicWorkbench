/**
 * 浏览器与登录态管理：创建带登录态的上下文、Cookie 自动续期。
 * 平台无关，通过 platform 上下文参数注入具体路径和域名。
 */
import fs from 'node:fs';
import { chromium } from 'playwright';
import { ensureDir } from './storage.js';

export const USER_AGENT =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

/**
 * 创建一个响应捕获器，解决 page.on('response') 异步回调的竞态问题。
 * 每个匹配的响应都会被登记为一个 pending promise，调用 flush() 时等待全部解析完成。
 *
 * @param {Page} page
 * @param {(url: string) => string|null} classify 返回捕获类型或 null（不捕获）
 * @param {(kind: string, data: object) => void} onData 解析成功后回填数据
 */
export function createResponseCollector(page, classify, onData) {
  const pending = new Set();

  page.on('response', (resp) => {
    const kind = classify(resp.url());
    if (!kind) return;
    const task = (async () => {
      try {
        const data = JSON.parse(await resp.text());
        if (data && data.code === 0) onData(kind, data);
      } catch (e) {
        // 忽略单个响应解析失败，不影响其他捕获
      }
    })();
    pending.add(task);
    task.finally(() => pending.delete(task));
  });

  return {
    /** 等待所有已触发的响应解析完成 */
    async flush() {
      await Promise.allSettled([...pending]);
    },
  };
}

/** 启动无头浏览器（统一使用本机 Microsoft Edge） */
export function launchBrowser() {
  return chromium.launch({ headless: true, channel: 'msedge' });
}

/** 启动有头浏览器（登录用，本机 Microsoft Edge） */
export function launchBrowserVisible() {
  return chromium.launch({ headless: false, channel: 'msedge' });
}

export function hasStorageState(platform) {
  return fs.existsSync(platform.stateFile);
}

/**
 * 从 cookie.txt 解析 Cookie 字符串（自动挑出 key=value 最多的一行，跳过中文说明）。
 */
export function loadCookies(platform) {
  const file = platform.cookieFile;
  if (!fs.existsSync(file)) {
    throw new Error(`缺少 ${file}，请先登录或填入 Cookie`);
  }
  const lines = fs.readFileSync(file, 'utf-8').split(/\r?\n/);
  const candidate = lines
    .map((l) => l.trim())
    .filter((l) => l && !/[\u4e00-\u9fa5]/.test(l) && /\S+\s*=\s*\S+/.test(l))
    .sort((a, b) => (b.match(/=/g) || []).length - (a.match(/=/g) || []).length)[0];
  if (!candidate) throw new Error(`未在 ${file} 中找到有效的 Cookie`);

  const cookieDomain = platform.config.cookieDomain;
  if (!cookieDomain) {
    throw new Error(`平台 ${platform.id} 的 platform.json 缺少 cookieDomain 配置`);
  }
  const cookies = candidate
    .split(';')
    .map((part) => {
      const idx = part.indexOf('=');
      if (idx < 0) return null;
      const name = part.slice(0, idx).trim();
      const value = part.slice(idx + 1).trim();
      if (!name || !value) return null;
      return { name, value, url: cookieDomain };
    })
    .filter(Boolean);
  if (!cookies.length) throw new Error('Cookie 解析失败，请检查格式');
  return cookies;
}

/** 创建带登录态的浏览器上下文 */
export async function createLoggedInContext(browser, platform) {
  const options = {
    viewport: { width: 1440, height: 900 },
    userAgent: USER_AGENT,
  };
  if (hasStorageState(platform)) {
    options.storageState = platform.stateFile;
    console.log(`[auth] [${platform.id}] 使用已保存的登录态`);
  } else {
    console.log(`[auth] [${platform.id}] 使用 cookie.txt`);
  }
  const context = await browser.newContext(options);
  if (!hasStorageState(platform)) {
    await context.addCookies(loadCookies(platform));
  }
  return context;
}

/** 保存登录态（登录脚本用） */
export async function saveStorageState(context, platform) {
  ensureDir(platform.configDir);
  await context.storageState({ path: platform.stateFile });
  return platform.stateFile;
}

/**
 * Cookie 自动续期：抓数成功后把浏览器里最新 Cookie 回写。
 */
export async function renewCookies(context, platform) {
  if (hasStorageState(platform)) {
    await saveStorageState(context, platform);
    return 'storage-state.json';
  }
  const cookieDomain = platform.config.cookieDomain;
  if (!cookieDomain) return null;
  const cookies = await context.cookies(cookieDomain);
  if (!cookies.length) return null;
  const str = cookies.map((c) => `${c.name}=${c.value}`).join('; ');
  ensureDir(platform.configDir);
  fs.writeFileSync(platform.cookieFile, str + '\n', 'utf-8');
  return 'cookie.txt';
}
