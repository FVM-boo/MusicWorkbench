/**
 * 番茄音频登录脚本：弹出有头浏览器，用户登录后保存登录态到本平台 config 目录。
 */
import readline from 'node:readline';
import { launchBrowserVisible, saveStorageState, USER_AGENT } from '../../../core/browser.js';
import { loadPlatform } from '../../../core/platform.js';

function waitForEnter(promptText) {
  return new Promise((resolve) => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    rl.question(promptText, () => {
      rl.close();
      resolve();
    });
  });
}

async function main() {
  const platform = loadPlatform(process.argv[2] || 'fanqie');
  const cfg = platform.config;
  console.log(`[login] [${cfg.name}] 正在打开浏览器...`);

  const browser = await launchBrowserVisible();
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    userAgent: USER_AGENT,
  });
  const page = await context.newPage();
  await page.goto(cfg.loginUrl || cfg.homeUrl, { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});

  console.log('\n==============================================');
  console.log(`请在弹出的浏览器里登录 ${cfg.name}`);
  console.log('登录成功、能看到数据中心后，回到这里按【回车】保存登录态');
  console.log('==============================================');
  await waitForEnter('登录完成后按回车继续... ');

  const saved = await saveStorageState(context, platform);
  console.log(`\n登录态已保存：${saved}`);
  console.log('以后抓数会自动使用，无需重复登录。');

  await browser.close();
}

main().catch((err) => {
  console.error('[login] 失败：', err.message);
  process.exit(1);
});
