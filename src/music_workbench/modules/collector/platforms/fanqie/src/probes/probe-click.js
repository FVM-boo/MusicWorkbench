/**
 * 交互探查脚本：依次点击页面上的时间周期按钮，捕获每次触发的接口请求和返回，
 * 用于确定 1/7/30/90 天（或 7/30/180/1年）各对应什么参数。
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
    const req = resp.request();
    const entry = { url, method: req.method(), status: resp.status(), postData: req.postData() || '' };
    try {
      entry.body = (await resp.text()).slice(0, 8000);
    } catch (e) {
      entry.body = `[err ${e.message}]`;
    }
    apiLog.push(entry);
  });

  await page.goto(platform.config.homeUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  const labels = ['近7天', '近30天', '近180天', '近1年'];
  for (const label of labels) {
    console.log(`\n>>> 点击「${label}」`);
    const before = apiLog.length;
    try {
      const el = page.getByText(label, { exact: true }).first();
      await el.click({ timeout: 5000 });
      await page.waitForTimeout(2500);
    } catch (e) {
      console.log(`   点击失败: ${e.message}`);
    }
    const newCalls = apiLog.slice(before);
    newCalls.forEach((c) => {
      const m = c.url.match(/\/api\/[^?]+/);
      const tr = c.url.match(/time_range=([^&]+)/);
      console.log(`   ${c.status} ${m ? m[0] : c.url.slice(0, 60)}  time_range=${tr ? tr[1] : '-'}`);
      if (c.url.includes('get_music_stat_trend') && c.body) {
        const d = JSON.parse(c.body);
        console.log(`   趋势点数: ${d.data?.music_stat_trend_list?.length || 0}`);
      }
    });
  }

  fs.writeFileSync(path.join(OUT_DIR, 'api-log-click.json'), JSON.stringify(apiLog, null, 2), 'utf-8');
  console.log(`\n共捕获 ${apiLog.length} 条接口，已保存 api-log-click.json`);
  await browser.close();
}

main().catch((err) => {
  console.error('[probe-click] 失败：', err.message);
  process.exit(1);
});
