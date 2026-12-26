/**
 * 探查"查看详情"：点击作品列表里的查看详情按钮，捕获详情接口和页面文本，
 * 确认是否有 1天/7天/30天/90天 的播放量数据。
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
  const browser = await launchBrowser();
  const context = await createLoggedInContext(browser, platform);
  const page = await context.newPage();

  const apiLog = [];
  page.on('response', async (resp) => {
    const url = resp.url();
    if (!url.includes('/api/')) return;
    const entry = { url, method: resp.request().method(), status: resp.status() };
    try {
      entry.body = (await resp.text()).slice(0, 8000);
    } catch (e) {
      entry.body = `[err ${e.message}]`;
    }
    apiLog.push(entry);
  });

  await page.goto(platform.config.homeUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  const before = apiLog.length;
  try {
    await page.getByText('查看详情', { exact: true }).first().click({ timeout: 5000 });
    await page.waitForTimeout(3000);
  } catch (e) {
    console.log('点击查看详情失败:', e.message);
  }

  console.log('=== 点击后新增接口 ===');
  apiLog.slice(before).forEach((c) => {
    const m = c.url.match(/\/api\/[^?]+/);
    console.log(`${c.status} ${m ? m[0] : c.url.slice(0, 80)}`);
    if (m && m[0].includes('detail')) console.log(c.body?.slice(0, 2000));
  });

  const pages = context.pages();
  console.log(`\n=== 当前标签页数: ${pages.length} ===`);
  for (let i = 0; i < pages.length; i++) {
    const text = await pages[i].locator('body').innerText().catch(() => '');
    fs.writeFileSync(path.join(OUT_DIR, `detail-page-${i}.txt`), text, 'utf-8');
    console.log(`--- 标签页 ${i}: ${pages[i].url()}`);
    console.log(text.slice(0, 2000));
  }

  fs.writeFileSync(path.join(OUT_DIR, 'api-log-detail.json'), JSON.stringify(apiLog, null, 2), 'utf-8');
  await browser.close();
}

main().catch((err) => {
  console.error('[probe-detail] 失败：', err.message);
  process.exit(1);
});
