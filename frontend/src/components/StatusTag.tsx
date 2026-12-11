import { Tag } from 'antd';

type StatusMap = Record<string, { label: string; color: string }>;

const TASK_STATUS: StatusMap = {
  pending: { label: '待执行', color: 'default' },
  collecting: { label: '采集中', color: 'processing' },
  parsing: { label: '解析中', color: 'processing' },
  clustering: { label: '聚类中', color: 'processing' },
  analyzing: { label: '分析中', color: 'processing' },
  done: { label: '已完成', color: 'green' },
  partial_done: { label: '部分完成', color: 'orange' },
  failed: { label: '失败', color: 'red' },
  interrupted: { label: '已中断', color: 'volcano' },
};

const HOST_STATUS: StatusMap = {
  unknown: { label: '未知', color: 'default' },
  ok: { label: '正常', color: 'green' },
  unreachable: { label: '不可达', color: 'red' },
  auth_failed: { label: '认证失败', color: 'red' },
  read_failed: { label: '读取失败', color: 'orange' },
  credential_error: { label: '凭证错误', color: 'volcano' },
};

const AI_STATUS: StatusMap = {
  pending: { label: '待分析', color: 'default' },
  running: { label: '分析中', color: 'processing' },
  success: { label: '已完成', color: 'green' },
  failed: { label: '失败', color: 'red' },
  skipped: { label: '已跳过', color: 'default' },
};

const HOST_RESULT_STATUS: StatusMap = {
  pending: { label: '等待中', color: 'default' },
  running: { label: '执行中', color: 'processing' },
  success: { label: '成功', color: 'green' },
  timeout: { label: '超时', color: 'orange' },
  unreachable: { label: '不可达', color: 'red' },
  auth_failed: { label: '认证失败', color: 'red' },
  read_failed: { label: '读取失败', color: 'orange' },
};

const LEVEL_STATUS: StatusMap = {
  DEBUG: { label: 'DEBUG', color: 'default' },
  INFO: { label: 'INFO', color: 'blue' },
  WARN: { label: 'WARN', color: 'orange' },
  WARNING: { label: 'WARN', color: 'orange' },
  ERROR: { label: 'ERROR', color: 'red' },
  FATAL: { label: 'FATAL', color: 'magenta' },
};

const TERMINAL_TASK_STATUSES = new Set(['done', 'partial_done', 'failed', 'interrupted']);

export function isTerminalTaskStatus(status?: string): boolean {
  return !!status && TERMINAL_TASK_STATUSES.has(status);
}

function render(value: string, map: StatusMap) {
  const item = map[value];
  if (!item) {
    return <Tag>{value}</Tag>;
  }
  return <Tag color={item.color}>{item.label}</Tag>;
}

export function TaskStatusTag({ status }: { status?: string }) {
  return render(status ?? '', TASK_STATUS);
}

export function HostStatusTag({ status }: { status?: string }) {
  return render(status ?? '', HOST_STATUS);
}

export function AiStatusTag({ status }: { status?: string }) {
  return render(status ?? '', AI_STATUS);
}

export function HostResultStatusTag({ status }: { status?: string }) {
  return render(status ?? '', HOST_RESULT_STATUS);
}

export function LevelTag({ level }: { level?: string }) {
  return render((level ?? '').toUpperCase(), LEVEL_STATUS);
}
