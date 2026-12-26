/**
 * 修改定时任务触发时间（交互式）。
 * 通过 schtasks /Change 直接改现有任务，无需卸载重装。
 */
import { spawnSync } from 'node:child_process';
import readline from 'node:readline';

const TASK_NAME = 'MusicDataFetch';

function run(args) {
  const r = spawnSync('schtasks', args, { encoding: 'utf8', shell: true });
  return { status: r.status, out: (r.stdout || '') + (r.stderr || '') };
}

function isAdmin() {
  const r = spawnSync('net', ['session'], { encoding: 'utf8', shell: true });
  return r.status === 0;
}

function ask(prompt) {
  return new Promise((resolve) => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    rl.question(prompt, (answer) => {
      rl.close();
      resolve(answer.trim());
    });
  });
}

/** 校验并规范化 HH:MM，返回 'HH:MM' 或 null */
function normalizeTime(input) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(input);
  if (!m) return null;
  const hh = Number(m[1]);
  const mm = Number(m[2]);
  if (hh < 0 || hh > 23 || mm < 0 || mm > 59) return null;
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
}

async function main() {
  console.log('==================== 修改定时任务时间 ====================\n');

  if (!isAdmin()) {
    console.error('需要管理员权限。');
    console.error('请关闭本窗口，右键 set-time.bat → 以管理员身份运行。\n');
    process.exit(1);
  }

  // 确认任务存在
  const query = run(['/Query', '/TN', TASK_NAME]);
  if (query.status !== 0) {
    console.error('未找到定时任务（可能还没安装）。');
    console.error('请先右键 install-task.bat → 以管理员身份运行，安装定时任务。\n');
    process.exit(1);
  }

  // 显示当前时间
  const detail = run(['/Query', '/TN', TASK_NAME, '/FO', 'LIST']);
  const timeMatch = /开始时间:\s*(\d{1,2}:\d{2})/.exec(detail.out);
  console.log(`当前触发时间：${timeMatch ? timeMatch[1] : '未知'}`);

  const input = await ask('请输入新时间（24小时制，如 09:30 或 20:00）：');
  const time = normalizeTime(input);
  if (!time) {
    console.error('\n时间格式不对。请输入 HH:MM，例如 09:30、20:00。');
    console.error('小时 00-23，分钟 00-59。\n');
    process.exit(1);
  }

  const change = run(['/Change', '/TN', TASK_NAME, '/ST', time]);
  if (change.status !== 0) {
    console.error('\n修改失败，系统返回：');
    console.error(change.out.trim());
    process.exit(1);
  }

  // 回读确认
  const after = run(['/Query', '/TN', TASK_NAME, '/FO', 'LIST']);
  const afterTime = /开始时间:\s*(\d{1,2}:\d{2})/.exec(after.out);
  console.log(`\n修改成功！每天 ${afterTime ? afterTime[1] : time} 自动抓取数据。`);
  console.log('无需重装任务，直接生效。\n');
}

main().catch((err) => {
  console.error('修改失败：', err.message);
  process.exit(1);
});
