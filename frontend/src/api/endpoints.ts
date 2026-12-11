import type {
  AlertRecord,
  AuditLog,
  CollectionTask,
  CollectionTaskCreate,
  ConnectionTestResult,
  DashboardSummary,
  Host,
  HostCreate,
  HostGroup,
  HostGroupCreate,
  HostGroupUpdate,
  HostUpdate,
  LlmSettings,
  LlmSettingsUpdate,
  LlmTestResult,
  LogEntry,
  LogSource,
  LogSourceCreate,
  LogSourceUpdate,
  NotificationChannel,
  NotificationChannelCreate,
  NotificationChannelUpdate,
  ParsingRule,
  ParsingRuleCreate,
  ParsingRuleTestRequest,
  ParsingRuleTestResponse,
  ParsingRuleUpdate,
  ReportDetail,
  ReportDiffResponse,
  ReportListItem,
  ReportReparseResult,
  Schedule,
  ScheduleCreate,
  ScheduleUpdate,
  TokenResponse,
  UserRead,
} from './types';
import { api } from './client';

export const authApi = {
  login: (username: string, password: string) =>
    api.post<TokenResponse>('/auth/login', { username, password }),
  me: () => api.get<UserRead>('/auth/me'),
  changePassword: (oldPassword: string, newPassword: string) =>
    api.post<{ ok: boolean; message: string }>('/auth/change-password', {
      old_password: oldPassword,
      new_password: newPassword,
    }),
};

export const hostGroupApi = {
  list: () => api.get<HostGroup[]>('/host-groups'),
  create: (payload: HostGroupCreate) => api.post<HostGroup>('/host-groups', payload),
  update: (id: number, payload: HostGroupUpdate) => api.patch<HostGroup>(`/host-groups/${id}`, payload),
  remove: (id: number) => api.del<void>(`/host-groups/${id}`),
  hosts: (id: number) => api.get<Host[]>(`/host-groups/${id}/hosts`),
};

export const hostApi = {
  list: (groupId?: number) => api.get<Host[]>('/hosts', { group_id: groupId }),
  create: (payload: HostCreate) => api.post<Host>('/hosts', payload),
  update: (id: number, payload: HostUpdate) => api.patch<Host>(`/hosts/${id}`, payload),
  remove: (id: number) => api.del<void>(`/hosts/${id}`),
  testConnection: (id: number) => api.post<ConnectionTestResult>(`/hosts/${id}/test-connection`, {}),
  batchTest: (groupId?: number) =>
    api.post<{ total: number; ok: number; failed: number }>(
      groupId ? `/hosts/batch-test?group_id=${groupId}` : '/hosts/batch-test',
      {},
    ),
};

export const ruleApi = {
  list: () => api.get<ParsingRule[]>('/parsing-rules'),
  create: (payload: ParsingRuleCreate) => api.post<ParsingRule>('/parsing-rules', payload),
  update: (id: number, payload: ParsingRuleUpdate) => api.patch<ParsingRule>(`/parsing-rules/${id}`, payload),
  remove: (id: number) => api.del<void>(`/parsing-rules/${id}`),
  test: (payload: ParsingRuleTestRequest) => api.post<ParsingRuleTestResponse>('/parsing-rules/test', payload),
};

export const logSourceApi = {
  list: (groupId?: number) => api.get<LogSource[]>('/log-sources', { group_id: groupId }),
  create: (payload: LogSourceCreate) => api.post<LogSource>('/log-sources', payload),
  update: (id: number, payload: LogSourceUpdate) => api.patch<LogSource>(`/log-sources/${id}`, payload),
  remove: (id: number) => api.del<void>(`/log-sources/${id}`),
};

export const taskApi = {
  create: (payload: CollectionTaskCreate) => api.post<CollectionTask>('/collection-tasks', payload),
  get: (id: number) => api.get<CollectionTask>(`/collection-tasks/${id}`),
  list: (sourceId?: number) => api.get<CollectionTask[]>('/collection-tasks', { source_id: sourceId }),
  reportId: (id: number) => api.get<{ report_id: number | null }>(`/collection-tasks/${id}/report-id`),
  retryFailed: (id: number) => api.post<CollectionTask>(`/collection-tasks/${id}/retry-failed`, {}),
};

export const reportApi = {
  list: (groupId?: number) => api.get<ReportListItem[]>('/reports', { group_id: groupId }),
  detail: (id: number) => api.get<ReportDetail>(`/reports/${id}`),
  logEntries: (
    id: number,
    params: { keyword?: string; level?: string; host_id?: number; is_parsed?: boolean; order?: 'desc' | 'asc' },
  ) =>
    api.get<LogEntry[]>(`/reports/${id}/log-entries`, {
      keyword: params.keyword,
      level: params.level,
      host_id: params.host_id,
      is_parsed: params.is_parsed,
      order: params.order ?? 'desc',
    }),
  exportMarkdown: (id: number) => api.getBlob(`/reports/${id}/export`),
  rerunAi: (id: number) => api.post<ReportDetail>(`/reports/${id}/ai-analysis`, {}),
  reparse: (id: number) => api.post<ReportReparseResult>(`/reports/${id}/reparse`, {}),
  ask: (id: number, question: string) => api.post<{ answer: string }>(`/reports/${id}/ask`, { question }),
  diff: (id: number) => api.get<ReportDiffResponse>(`/reports/${id}/diff`),
};

export const scheduleApi = {
  list: () => api.get<Schedule[]>('/schedules'),
  create: (payload: ScheduleCreate) => api.post<Schedule>('/schedules', payload),
  update: (id: number, payload: ScheduleUpdate) => api.patch<Schedule>(`/schedules/${id}`, payload),
  remove: (id: number) => api.del<void>(`/schedules/${id}`),
  trigger: (id: number) => api.post<{ task_id: number }>(`/schedules/${id}/trigger`, {}),
};

export const channelApi = {
  list: (groupId?: number) => api.get<NotificationChannel[]>('/notification-channels', { group_id: groupId }),
  create: (payload: NotificationChannelCreate) =>
    api.post<NotificationChannel>('/notification-channels', payload),
  update: (id: number, payload: NotificationChannelUpdate) =>
    api.patch<NotificationChannel>(`/notification-channels/${id}`, payload),
  remove: (id: number) => api.del<void>(`/notification-channels/${id}`),
  test: (id: number) => api.post<{ ok: boolean; message: string }>(`/notification-channels/${id}/test`, {}),
  alerts: (limit = 100) => api.get<AlertRecord[]>('/notification-channels/alerts', { limit }),
};

export const auditApi = {
  list: (limit: number) => api.get<AuditLog[]>('/audit-logs', { limit }),
};

export const settingsApi = {
  getLlm: () => api.get<LlmSettings>('/settings/llm'),
  updateLlm: (payload: LlmSettingsUpdate) => api.put<LlmSettings>('/settings/llm', payload),
  testLlm: () => api.post<LlmTestResult>('/settings/llm/test', {}),
};

export const dashboardApi = {
  summary: () => api.get<DashboardSummary>('/dashboard/summary'),
};
