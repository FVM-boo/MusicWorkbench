/**
 * 统一错误诊断：把技术异常翻译成人能看懂的原因和处理步骤。
 * 平台无关，提示中用 platform.name 指代具体平台。
 */
export function diagnose(err, platform) {
  const msg = String(err?.message || err || '');
  const name = platform?.config?.name || '平台';
  console.error('\n==================== 抓取失败 ====================');

  if (msg.includes('未抓到概览') || msg.includes('登录态失效') || msg.includes('登录态已过期')) {
    console.error(`原因：${name}的登录态已过期，网站不再放行数据。`);
    console.error('处理：双击 login.bat 重新登录一次即可（约 1 分钟）。');
  } else if (/cookie\.txt|Cookie 解析失败|填入 Cookie/i.test(msg)) {
    console.error(`原因：${name}的登录凭证缺失或格式不对。`);
    console.error('处理：双击 login.bat 重新登录，或检查 config/cookie.txt。');
  } else if (/net::ERR|ECONNRESET|ETIMEDOUT|ENOTFOUND|timeout/i.test(msg)) {
    console.error('原因：网络连接失败或超时。');
    console.error('处理：① 确认电脑能上网；② 确认能打开目标网站；③ 稍后重试。');
  } else if (/Executable doesn't exist|browser.*not found|chromium/i.test(msg)) {
    console.error('原因：浏览器内核缺失。');
    console.error('处理：双击 setup.bat 重新安装运行环境。');
  } else if (/ENOENT|Cannot find module|MODULE_NOT_FOUND/.test(msg)) {
    console.error('原因：程序文件不完整。');
    console.error('处理：双击 setup.bat 重新安装依赖。');
  } else if (msg.includes('页面结构') || msg.includes('未抓到趋势')) {
    console.error('原因：目标网站页面结构可能已改版，数据接口对不上。');
    console.error('处理：把本窗口截图发给开发者，需要重新探查接口。');
  } else if (msg.includes('不存在') || msg.includes('registry') || msg.includes('platform.json') || msg.includes('cookieDomain')) {
    console.error('原因：平台配置问题。');
    console.error('处理：检查 platforms/registry.json 和对应平台的 platform.json。');
  } else {
    console.error('原因：未知错误。');
    console.error('原始信息：' + msg);
    console.error('处理：把本窗口截图发给开发者。');
  }
  console.error('==================================================\n');
}
