/**
 * 新平台抓数脚本模板。
 * 复制整个 _template 目录到 platforms/<新平台ID>/ 后，按平台实际情况改造本文件。
 *
 * 通用能力来自 core/，平台元数据来自 platform.json。
 * 通常只需改：监听的接口特征、从响应里取哪个字段、点击哪些时间按钮。
 */
import { launchBrowser, createLoggedInContext, createResponseCollector, renewCookies } from '../../../core/browser.js';
import {
  ensureDir,
  tsToDate,
  readNumericCsv,
  writeNumericCsv,
  readCsvMap,
  writeCsvMap,
  windowSum,
  upsertRow,
} from '../../../core/storage.js';
import { diagnose } from '../../../core/diagnose.js';
import { loadPlatform } from '../../../core/platform.js';

const platformId = process.argv[2] || 'newplatform';
const platform = loadPlatform(platformId);
const cfg = platform.config;

const { historyFile, reportFile, dataDir } = platform;
const HISTORY_HEADER = `日期,${cfg.history.label}`;
const REPORT_HEADER = cfg.report.header;
const WINDOWS = cfg.timeWindows;

async function main() {
  ensureDir(dataDir);
  console.log(`[fetch] [${cfg.name}] 启动浏览器...`);

  const browser = await launchBrowser();
  const context = await createLoggedInContext(browser, platform);
  const page = await context.newPage();

  const captured = { overview: null, trend: [] };
  const collector = createResponseCollector(
    page,
    (url) => {
      if (url.includes(cfg.api.overview)) return 'overview';
      if (url.includes(cfg.api.trend)) return 'trend';
      return null;
    },
    (kind, data) => {
      if (kind === 'overview') captured.overview = data.data;
      if (kind === 'trend' && data.data?.[cfg.api.trendListField]) {
        data.data[cfg.api.trendListField].forEach((p) => {
          const value = Number(p[cfg.metric.apiField]);
          if (!Number.isFinite(value)) return;
          if (!captured.trend.some((x) => x.date === p.date)) {
            captured.trend.push({ date: p.date, value });
          }
        });
      }
    },
  );

  await page.goto(cfg.homeUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(3500);

  for (const label of cfg.api.trendTimeButtons) {
    try {
      await page.getByText(label, { exact: true }).first().click({ timeout: 4000 });
      await page.waitForTimeout(1200);
    } catch (e) {
      console.log(`[fetch] 点击「${label}」跳过：${e.message}`);
    }
  }

  await collector.flush();

  if (!captured.overview) {
    await browser.close();
    throw new Error('未抓到概览数据，登录态失效');
  }
  if (!captured.trend.length) {
    await browser.close();
    throw new Error('未抓到趋势数据，页面结构可能变化');
  }

  const history = readNumericCsv(historyFile);
  captured.trend.forEach((p) => history.set(tsToDate(p.date), p.value));
  writeNumericCsv(historyFile, HISTORY_HEADER, history, 4);

  const dates = [...history.keys()].sort();
  const latestDate = dates[dates.length - 1];
  const sums = WINDOWS.map((d) => windowSum(history, latestDate, d));
  const runAt = new Date().toLocaleString('zh-CN', { hour12: false });
  const cumulative = Number(captured.overview[cfg.metric.apiField]) || 0;

  const reportRow = [
    latestDate,
    ...sums.map((s) => s.sum.toFixed(2)),
    cumulative.toFixed(2),
    String(history.size),
    ...sums.map((s) => String(s.count)),
    runAt,
  ];
  const reports = readCsvMap(reportFile, REPORT_HEADER.split(',').length, (k) => /^\d{4}-\d{2}-\d{2}$/.test(k));
  upsertRow(reports, latestDate, reportRow);
  writeCsvMap(reportFile, REPORT_HEADER, reports);

  console.log(`\n==================== 抓取结果 · ${cfg.name} ====================`);
  console.log(`统计日期        : ${latestDate}`);
  WINDOWS.forEach((d, i) => {
    console.log(`近${String(d).padStart(2)}天${cfg.metric.name}: ${sums[i].sum.toFixed(2)}  (覆盖 ${sums[i].count} 天)`);
  });
  console.log(`累计${cfg.metric.name}    : ${cumulative.toFixed(2)}`);
  console.log(`本地历史天数    : ${history.size}`);
  console.log('==================================================');

  try {
    const renewed = await renewCookies(context, platform);
    if (renewed) console.log(`\n登录态已自动续期（${renewed}）。`);
  } catch (e) {
    console.log('\n登录态续期跳过：' + e.message);
  }

  await browser.close();
}

main().catch((err) => {
  diagnose(err, platform);
  process.exit(1);
});
