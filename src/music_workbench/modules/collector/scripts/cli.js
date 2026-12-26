/**
 * 统一命令行入口。所有 bat 都通过这里调度，新增平台无需改 bat。
 *
 * 用法：
 *   node scripts/cli.js fetch [平台ID]   # 抓指定平台（默认平台）
 *   node scripts/cli.js fetch all        # 抓所有已启用平台
 *   node scripts/cli.js login [平台ID]   # 登录指定平台
 *   node scripts/cli.js list             # 列出所有平台
 */
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { PROJECT_ROOT, listPlatforms, defaultPlatformId, loadPlatform } from '../core/platform.js';
import { diagnose } from '../core/diagnose.js';

const NODE = process.execPath;

function runScript(relativePath, args = []) {
  const scriptPath = path.join(PROJECT_ROOT, relativePath);
  if (!fs.existsSync(scriptPath)) {
    console.error(`[cli] 找不到脚本：${scriptPath}`);
    return 1;
  }
  const result = spawnSync(NODE, [scriptPath, ...args], {
    stdio: 'inherit',
    cwd: PROJECT_ROOT,
  });
  if (result.error) {
    console.error(`[cli] 启动失败：${result.error.message}`);
    return 1;
  }
  return result.status ?? 1;
}

function cmdList() {
  const ids = listPlatforms();
  console.log('已注册平台：');
  ids.forEach((id) => {
    const p = loadPlatform(id);
    console.log(`  - ${id.padEnd(12)} ${p.config.name}  (${p.config.homeUrl})`);
  });
  console.log(`默认平台：${defaultPlatformId()}`);
  return 0;
}

function cmdFetch(target) {
  if (!target || target === 'all') {
    const ids = listPlatforms();
    console.log(`即将抓取 ${ids.length} 个平台：${ids.join(', ')}\n`);
    let failed = 0;
    for (const id of ids) {
      console.log(`\n########## 平台：${id} ##########`);
      const code = runScript(path.join('platforms', id, 'src', 'fetch.js'), [id]);
      if (code !== 0) failed++;
    }
    console.log(`\n全部完成。失败平台数：${failed}`);
    return failed > 0 ? 1 : 0;
  }
  // loadPlatform 会在平台不存在/被禁用时抛错，起到校验作用
  loadPlatform(target);
  return runScript(path.join('platforms', target, 'src', 'fetch.js'), [target]);
}

function cmdLogin(target) {
  const id = target || defaultPlatformId();
  loadPlatform(id);
  return runScript(path.join('platforms', id, 'src', 'login.js'), [id]);
}

function main() {
  const [cmd, target] = process.argv.slice(2);
  switch (cmd) {
    case 'list':
      return cmdList();
    case 'fetch':
      return cmdFetch(target);
    case 'login':
      return cmdLogin(target);
    default:
      console.log('用法：');
      console.log('  node scripts/cli.js list               列出平台');
      console.log('  node scripts/cli.js fetch [平台ID]     抓指定平台（默认平台）');
      console.log('  node scripts/cli.js fetch all          抓所有平台');
      console.log('  node scripts/cli.js login [平台ID]     登录指定平台');
      return 1;
  }
}

try {
  process.exit(main());
} catch (err) {
  diagnose(err);
  process.exit(1);
}
