/**
 * 番茄音频抓数脚本。
 * 平台特有逻辑：接口特征、趋势按钮、字段映射。
 * 通用能力（浏览器/登录态/CSV/诊断）来自 core/。
 * 元数据（指标名/接口名/时间窗口）来自 platform.json。
 */
import fs from 'node:fs';
import path from 'node:path';
import {
  launchBrowser,
  createLoggedInContext,
  createResponseCollector,
  renewCookies,
} from '../../../core/browser.js';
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

/** 从命令行参数解析平台 ID，默认 fanqie */
const platformId = process.argv[2] || 'fanqie';
const platform = loadPlatform(platformId);
const cfg = platform.config;

const { historyFile, reportFile, dataDir } = platform;
const HISTORY_HEADER = `日期,${cfg.history.label}`;
const REPORT_HEADER = cfg.report.header;
const WINDOWS = cfg.timeWindows;

async function main() {
  ensureDir(dataDir);
  console.log(`[fetch] [${cfg.name}] 启动浏览器，正在打开数据中心...`);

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

  // 点击时间按钮，触发不同 time_range 的接口以拿到更多历史点
  for (const label of cfg.api.trendTimeButtons) {
    try {
      await page.getByText(label, { exact: true }).first().click({ timeout: 4000 });
      await page.waitForTimeout(1200);
    } catch (e) {
      console.log(`[fetch] 点击「${label}」跳过：${e.message}`);
    }
  }

  // 等待所有响应解析完成，消除异步竞态
  await collector.flush();

  if (!captured.overview) {
    await browser.close();
    throw new Error('未抓到概览数据，登录态失效');
  }
  if (!captured.trend.length) {
    await browser.close();
    throw new Error('未抓到趋势数据，页面结构可能变化');
  }

  // 合并历史（数值型 CSV）
  const history = readNumericCsv(historyFile);
  captured.trend.forEach((p) => {
    history.set(tsToDate(p.date), p.value);
  });
  writeNumericCsv(historyFile, HISTORY_HEADER, history, 4);

  const dates = [...history.keys()].sort();
  const latestDate = dates[dates.length - 1];
  const sums = WINDOWS.map((d) => windowSum(history, latestDate, d));

  const runAt = new Date().toLocaleString('zh-CN', { hour12: false });
  const cumulative = Number(captured.overview[cfg.metric.apiField]) || 0;

  // 组装报告行：统计日期 + 各窗口值 + 累计 + 历史天数 + 各覆盖天数 + 运行时间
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
  console.log(`历史库: ${historyFile}`);
  console.log(`日报表: ${reportFile}`);

  // 顺带采集「成品发行」页签的作品状态数量（已上架/未通过/已下架/审核中）
  try {
    const statusUrl = 'https://www.novelfm.com/creator/music/finished/ugc';
    await page.goto(statusUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.locator('.music-tabs-title').first().waitFor({ state: 'visible', timeout: 15000 });
    await page.waitForTimeout(1200);
    const tabs = await page.locator('.arco-tabs-header-title .music-tabs-title').allInnerTexts();
    const counts = {};
    for (const raw of tabs) {
      const m = raw.match(/^(.+?)[·:]\s*(\d+)/);
      if (m) counts[m[1].trim()] = Number(m[2]);
    }
    const wanted = ['已上架', '未通过', '已下架', '审核中'];
    if (!wanted.some((k) => Number.isFinite(counts[k]))) {
      throw new Error('未解析到状态页签数量');
    }
    const statusRow = {
      date: latestDate,
      updated_at: new Date().toLocaleString('zh-CN', { hour12: false }),
      all: counts['全部'] ?? 0,
      待授权: counts['待授权'] ?? 0,
      已上架: counts['已上架'] ?? 0,
      未通过: counts['未通过'] ?? 0,
      已下架: counts['已下架'] ?? 0,
      审核中: counts['审核中'] ?? 0,
    };
    const statusFile = path.join(dataDir, 'works_status.json');
    fs.writeFileSync(statusFile, JSON.stringify(statusRow, null, 2) + '\n', 'utf-8');
    console.log(`=== 作品状态：已上架 ${statusRow['已上架']} / 未通过 ${statusRow['未通过']} / 已下架 ${statusRow['已下架']} / 审核中 ${statusRow['审核中']} ===`);
    console.log(`作品状态文件: ${statusFile}`);
  } catch (e) {
    console.log(`[fetch] 作品状态采集跳过（不影响作品指数）：${e.message}`);
  }

  if (sums[sums.length - 1].count < WINDOWS[WINDOWS.length - 1]) {
    console.log(`\n提示: 长周期数据来自本地每日累积，当前历史不足，运行天数越多越准。`);
  }

  // Cookie 自动续期
  try {
    const renewed = await renewCookies(context, platform);
    if (renewed) console.log(`\n登录态已自动续期（${renewed}）。`);
  } catch (e) {
    console.log('\n登录态续期跳过（不影响本次结果）：' + e.message);
  }

  await browser.close();
}

main().catch((err) => {
  diagnose(err, platform);
  process.exit(1);
});
