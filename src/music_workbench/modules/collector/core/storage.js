/**
 * 通用数据存储工具：CSV 读写、去重、排序、时间窗口计算。
 * 平台无关，所有平台的抓数脚本都复用这里的能力。
 */
import fs from 'node:fs';

/** 确保目录存在 */
export function ensureDir(dir) {
  fs.mkdirSync(dir, { recursive: true });
}

/** 时间戳(秒) -> YYYY-MM-DD（本地时区） */
export function tsToDate(ts) {
  const d = new Date(ts * 1000);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

/** 日期字符串 -> 时间戳(毫秒) */
export function dateToMs(dateStr) {
  const [y, m, d] = dateStr.split('-').map(Number);
  return new Date(y, m - 1, d).getTime();
}

/**
 * 读取 CSV 为 Map<第一列, 字段数组>。
 * 可指定校验函数过滤损坏行（如日期格式不对）。
 */
export function readCsvMap(file, headerCols, validate) {
  const map = new Map();
  if (!fs.existsSync(file)) return map;
  const lines = fs.readFileSync(file, 'utf-8').trim().split(/\r?\n/);
  for (const line of lines.slice(1)) {
    const cols = line.split(',').map((c) => c.trim());
    if (headerCols && cols.length !== headerCols) continue;
    const key = cols[0];
    if (!key || (validate && !validate(key))) continue;
    map.set(key, cols);
  }
  return map;
}

/** 按 key 升序写出 CSV（header + 各行） */
export function writeCsvMap(file, header, map) {
  const sorted = [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  const content = [header, ...sorted.map(([, cols]) => cols.join(','))].join('\n');
  fs.writeFileSync(file, content + '\n', 'utf-8');
}

/** 数值型 CSV（如 history: 日期,数值）读成 Map<date, number> */
export function readNumericCsv(file) {
  const map = new Map();
  if (!fs.existsSync(file)) return map;
  const lines = fs.readFileSync(file, 'utf-8').trim().split(/\r?\n/);
  for (const line of lines.slice(1)) {
    const [date, value] = line.split(',');
    if (date && value && !Number.isNaN(Number(value))) {
      map.set(date.trim(), Number(value));
    }
  }
  return map;
}

/** 写出数值型 CSV，按日期升序；跳过非有限数值，避免 NaN 污染历史库 */
export function writeNumericCsv(file, header, map, decimals = 4) {
  const rows = [...map.entries()]
    .filter(([, v]) => Number.isFinite(v))
    .sort((a, b) => a[0].localeCompare(b[0]));
  const content = [header, ...rows.map(([d, v]) => `${d},${v.toFixed(decimals)}`)].join('\n');
  fs.writeFileSync(file, content + '\n', 'utf-8');
}

/** 计算截至 latestDate 的 N 天窗口累计（按自然日，含当天） */
export function windowSum(map, latestDate, days) {
  const endMs = dateToMs(latestDate);
  let sum = 0;
  let count = 0;
  for (const [date, value] of map.entries()) {
    const diffDays = Math.round((endMs - dateToMs(date)) / 86400000);
    if (diffDays >= 0 && diffDays < days) {
      sum += value;
      count++;
    }
  }
  return { sum, count };
}

/** 插入/更新一行到 Map（供 writeCsvMap 落盘），实现去重覆盖 */
export function upsertRow(map, key, row) {
  map.set(key, row);
  return map;
}
