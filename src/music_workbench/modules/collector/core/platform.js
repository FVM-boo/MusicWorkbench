/**
 * 平台配置加载器：负责发现平台、读取平台元数据、解析各平台的文件路径。
 * 新增平台时只需在 platforms/ 下建目录并注册到 registry.json，无需改核心代码。
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

export const PROJECT_ROOT = path.resolve(__dirname, '..');
/**
 * 平台配置目录：默认随代码走（新工作台内）。
 * 环境变量 COLLECTOR_PLATFORMS_DIR 可指向历史数据位置，实现「代码迁移、数据留原地」。
 */
export const PLATFORMS_DIR = process.env.COLLECTOR_PLATFORMS_DIR
  ? path.resolve(process.env.COLLECTOR_PLATFORMS_DIR)
  : path.join(PROJECT_ROOT, 'platforms');
export const REGISTRY_FILE = path.join(PLATFORMS_DIR, 'registry.json');
export const TEMPLATE_DIR = path.join(PLATFORMS_DIR, '_template');

/** 读取平台注册表 */
export function loadRegistry() {
  if (!fs.existsSync(REGISTRY_FILE)) {
    throw new Error('缺少平台注册表 platforms/registry.json');
  }
  return JSON.parse(fs.readFileSync(REGISTRY_FILE, 'utf-8'));
}

/** 列出所有已注册且配置完整的平台 ID */
export function listPlatforms() {
  const reg = loadRegistry();
  return (reg.platforms || []).filter((id) => fs.existsSync(path.join(PLATFORMS_DIR, id, 'platform.json')));
}

/** 获取默认平台 ID */
export function defaultPlatformId() {
  const reg = loadRegistry();
  return reg.default || (reg.platforms || [])[0];
}

/**
 * 加载平台，返回统一上下文对象：
 * { id, config, dir, configDir, dataDir, cookieFile, stateFile, historyFile, reportFile }
 */
export function loadPlatform(id) {
  if (!id) throw new Error('未指定平台 ID');
  const dir = path.join(PLATFORMS_DIR, id);
  const configFile = path.join(dir, 'platform.json');
  if (!fs.existsSync(configFile)) {
    throw new Error(`平台「${id}」不存在或缺少 platform.json`);
  }
  const config = JSON.parse(fs.readFileSync(configFile, 'utf-8'));
  if (config.enabled === false) {
    throw new Error(`平台「${id}」已被禁用`);
  }
  const configDir = path.join(dir, 'config');
  const dataDir = path.join(dir, 'data');
  return {
    id,
    config,
    dir,
    configDir,
    dataDir,
    cookieFile: path.join(configDir, 'cookie.txt'),
    stateFile: path.join(configDir, 'storage-state.json'),
    historyFile: path.join(dataDir, 'history.csv'),
    reportFile: path.join(dataDir, 'report.csv'),
    probeDir: path.join(dataDir, 'probe'),
  };
}
