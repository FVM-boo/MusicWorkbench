/**
 * 页面探查脚本：注入 Cookie 打开数据中心，记录所有网络请求和页面文本，
 * 目的是定位播放量数据的真实接口，为正式抓数脚本提供依据。
 */
import fs from 'node:fs';
import path from 'node:path';
import { launchBrowser, createLoggedInContext } from '../../../../core/browser.js';
import { ensureDir } from '../../../../core/storage.js';
import { loadPlatform } from '../../../../core/platform.js';

const platform = loadPlatform(process.argv[2] || 'fanqie');
const OUT_DIR = platform.probeDir;

async function main() {
  ensureDir(OUT_DIR);
  console.log('[probe] 正在启动浏览器...');

  const browser = await launchBrowser();
  const context = await createLoggedInContext(browser, platform);
  const page = await context.newPage();

  const apiLog = [];
  const pending = new Set();
  // 监听所有响应，重点记录 JSON 接口。同步登记条目，异步填充 body，
  // 并在写文件前 flush，避免异步竞态导致 api-log 不完整。
  page.on('response', (resp) => {
    const req = resp.request();
    const type = req.resourceType();
    const entry = {
      url: resp.url(),
      method: req.method(),
      status: resp.status(),
      type,
      postData: req.postData() || '',
      contentType: resp.headers()['content-type'] || '',
    };
    apiLog.push(entry);
    if (['xhr', 'fetch'].includes(type)) {
      const task = (async () => {
        try {
          entry.body = (await resp.text()).slice(0, 20000);
        } catch (e) {
          entry.body = `[读取失败: ${e.message}]`;
        }
      })();
      pending.add(task);
      task.finally(() => pending.delete(task));
    }
  });

  console.log('[probe] 正在打开数据中心...');
  await page.goto(platform.config.homeUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(6000);
  await Promise.allSettled([...pending]);

  // 保存页面文本
  const bodyText = await page.locator('body').innerText().catch(() => '');
  fs.writeFileSync(path.join(OUT_DIR, 'page-text.txt'), bodyText, 'utf-8');

  // 保存页面 HTML（分析按钮/切换器结构用）
  const html = await page.content();
  fs.writeFileSync(path.join(OUT_DIR, 'page.html'), html, 'utf-8');

  // 截图
  await page.screenshot({ path: path.join(OUT_DIR, 'screenshot.png'), fullPage: true });

  // 保存接口日志
  fs.writeFileSync(path.join(OUT_DIR, 'api-log.json'), JSON.stringify(apiLog, null, 2), 'utf-8');

  console.log(`[probe] 完成。共捕获 ${apiLog.length} 条请求。`);
  console.log('[probe] 疑似数据接口（xhr/fetch）：');
  apiLog
    .filter((e) => ['xhr', 'fetch'].includes(e.type))
    .forEach((e) => console.log(`  ${e.status} ${e.method} ${e.url}`));
  console.log('[probe] 页面文本预览：');
  console.log(bodyText.slice(0, 1500));
  console.log(`[probe] 产物目录：${OUT_DIR}`);

  await browser.close();
}

main().catch((err) => {
  console.error('[probe] 失败：', err.message);
  process.exit(1);
});
