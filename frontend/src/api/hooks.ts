import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { QueryKey } from '@tanstack/react-query';
import {
  auditApi,
  authApi,
  channelApi,
  dashboardApi,
  hostApi,
  hostGroupApi,
  logSourceApi,
  reportApi,
  ruleApi,
  scheduleApi,
  settingsApi,
  taskApi,
} from './endpoints';
import type {
  CollectionTaskCreate,
  HostCreate,
  HostGroupCreate,
  HostUpdate,
  LlmSettingsUpdate,
  LogSourceCreate,
  LogSourceUpdate,
  NotificationChannelCreate,
  NotificationChannelUpdate,
  ParsingRuleCreate,
  ParsingRuleTestRequest,
  ParsingRuleUpdate,
  ReportListItem,
  ScheduleCreate,
  ScheduleUpdate,
} from './types';

const TERMINAL_TASK_STATUSES = new Set(['done', 'partial_done', 'failed', 'interrupted']);

export const queryKeys = {
  currentUser: ['current-user'] as QueryKey,
  dashboard: ['dashboard'] as QueryKey,
  hostGroups: ['host-groups'] as QueryKey,
  hosts: (groupId?: number) => ['hosts', groupId ?? 'all'] as QueryKey,
  rules: ['parsing-rules'] as QueryKey,
  logSources: (groupId?: number) => ['log-sources', groupId ?? 'all'] as QueryKey,
  schedules: ['schedules'] as QueryKey,
  channels: (groupId?: number) => ['channels', groupId ?? 'all'] as QueryKey,
  alerts: (limit: number) => ['alerts', limit] as QueryKey,
  reports: (groupId?: number) => ['reports', groupId ?? 'all'] as QueryKey,
  report: (id: number) => ['report', id] as QueryKey,
  reportDiff: (id: number) => ['report-diff', id] as QueryKey,
  logEntries: (id: number, keyword: string, level: string, hostId?: number, isParsed?: string, order = 'desc') =>
    ['log-entries', id, keyword, level, hostId ?? 'all', isParsed ?? 'all', order] as QueryKey,
  auditLogs: (limit: number) => ['audit-logs', limit] as QueryKey,
  llmSettings: ['llm-settings'] as QueryKey,
  task: (id: number) => ['task', id] as QueryKey,
};

export function useCurrentUser() {
  return useQuery({ queryKey: queryKeys.currentUser, queryFn: () => authApi.me() });
}

export function useDashboardSummary() {
  return useQuery({
    queryKey: queryKeys.dashboard,
    queryFn: () => dashboardApi.summary(),
    refetchInterval: 15000,
  });
}

export function useHostGroups() {
  return useQuery({ queryKey: queryKeys.hostGroups, queryFn: () => hostGroupApi.list() });
}

export function useHosts(groupId?: number) {
  return useQuery({ queryKey: queryKeys.hosts(groupId), queryFn: () => hostApi.list(groupId) });
}

export function useParsingRules() {
  return useQuery({ queryKey: queryKeys.rules, queryFn: () => ruleApi.list() });
}

export function useParsingRuleMutations() {
  const refresh = useRefresh([queryKeys.rules]);
  const create = useMutation({
    mutationFn: (payload: ParsingRuleCreate) => ruleApi.create(payload),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: ParsingRuleUpdate }) => ruleApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: number) => ruleApi.remove(id),
    onSuccess: refresh,
  });
  const test = useMutation({
    mutationFn: (payload: ParsingRuleTestRequest) => ruleApi.test(payload),
  });
  return { create, update, remove, test };
}

export function useLogSources(groupId?: number) {
  return useQuery({ queryKey: queryKeys.logSources(groupId), queryFn: () => logSourceApi.list(groupId) });
}

export function useSchedules() {
  return useQuery({ queryKey: queryKeys.schedules, queryFn: () => scheduleApi.list() });
}

export function useChannels(groupId?: number) {
  return useQuery({ queryKey: queryKeys.channels(groupId), queryFn: () => channelApi.list(groupId) });
}

export function useAlertRecords(limit = 100) {
  return useQuery({ queryKey: queryKeys.alerts(limit), queryFn: () => channelApi.alerts(limit) });
}

export function useReports(groupId?: number) {
  return useQuery({
    queryKey: queryKeys.reports(groupId),
    queryFn: () => reportApi.list(groupId),
    refetchInterval: (query) => {
      const items = (query.state.data as ReportListItem[] | undefined) ?? [];
      const hasRunning = items.some((r) => r.task_status && !TERMINAL_TASK_STATUSES.has(r.task_status));
      return hasRunning ? 3000 : false;
    },
  });
}

export function useAuditLogs(limit: number) {
  return useQuery({ queryKey: queryKeys.auditLogs(limit), queryFn: () => auditApi.list(limit) });
}

export function useLlmSettings() {
  return useQuery({ queryKey: queryKeys.llmSettings, queryFn: () => settingsApi.getLlm() });
}

export function useLlmSettingsMutations() {
  const refresh = useRefresh([queryKeys.llmSettings]);
  const update = useMutation({
    mutationFn: (payload: LlmSettingsUpdate) => settingsApi.updateLlm(payload),
    onSuccess: refresh,
  });
  const test = useMutation({ mutationFn: () => settingsApi.testLlm() });
  return { update, test };
}

export function useTask(taskId?: number, refetchInterval: number | false = false) {
  return useQuery({
    queryKey: queryKeys.task(taskId ?? 0),
    queryFn: () => taskApi.get(taskId as number),
    enabled: !!taskId,
    refetchInterval,
  });
}

function useRefresh(keys: QueryKey[]) {
  const queryClient = useQueryClient();
  return () => keys.forEach((key) => queryClient.invalidateQueries({ queryKey: key }));
}

export function useHostGroupMutations() {
  const refresh = useRefresh([queryKeys.hostGroups, queryKeys.dashboard]);
  const create = useMutation({ mutationFn: (payload: HostGroupCreate) => hostGroupApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: HostGroupCreate }) => hostGroupApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => hostGroupApi.remove(id), onSuccess: refresh });
  return { create, update, remove };
}

export function useHostMutations(groupId?: number) {
  const refresh = useRefresh([queryKeys.hosts(groupId), queryKeys.hosts(), queryKeys.hostGroups, queryKeys.dashboard]);
  const create = useMutation({ mutationFn: (payload: HostCreate) => hostApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: HostUpdate }) => hostApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => hostApi.remove(id), onSuccess: refresh });
  const testConnection = useMutation({
    mutationFn: (id: number) => hostApi.testConnection(id),
    onSuccess: refresh,
  });
  const batchTest = useMutation({
    mutationFn: (targetGroupId?: number) => hostApi.batchTest(targetGroupId),
    onSuccess: refresh,
  });
  return { create, update, remove, testConnection, batchTest };
}

export function useLogSourceMutations(groupId?: number) {
  const refresh = useRefresh([queryKeys.logSources(groupId), queryKeys.logSources(), queryKeys.dashboard]);
  const create = useMutation({ mutationFn: (payload: LogSourceCreate) => logSourceApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: LogSourceUpdate }) => logSourceApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => logSourceApi.remove(id), onSuccess: refresh });
  return { create, update, remove };
}

export function useTaskMutations() {
  const queryClient = useQueryClient();
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['reports'] });
    queryClient.invalidateQueries({ queryKey: queryKeys.dashboard });
  };
  const create = useMutation({
    mutationFn: (payload: CollectionTaskCreate) => taskApi.create(payload),
    onSuccess: invalidate,
  });
  const retryFailed = useMutation({
    mutationFn: (taskId: number) => taskApi.retryFailed(taskId),
    onSuccess: invalidate,
  });
  return { create, retryFailed };
}

export function useScheduleMutations() {
  const queryClient = useQueryClient();
  const refresh = useRefresh([queryKeys.schedules, queryKeys.dashboard]);
  const create = useMutation({ mutationFn: (payload: ScheduleCreate) => scheduleApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: ScheduleUpdate }) => scheduleApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => scheduleApi.remove(id), onSuccess: refresh });
  const trigger = useMutation({
    mutationFn: (id: number) => scheduleApi.trigger(id),
    onSuccess: () => {
      refresh();
      queryClient.invalidateQueries({ queryKey: ['reports'] });
    },
  });
  return { create, update, remove, trigger };
}

export function useChannelMutations(groupId?: number) {
  const refresh = useRefresh([queryKeys.channels(groupId), queryKeys.channels()]);
  const create = useMutation({
    mutationFn: (payload: NotificationChannelCreate) => channelApi.create(payload),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: NotificationChannelUpdate }) =>
      channelApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => channelApi.remove(id), onSuccess: refresh });
  const test = useMutation({ mutationFn: (id: number) => channelApi.test(id) });
  return { create, update, remove, test };
}

export function useReportMutations(id: number) {
  const queryClient = useQueryClient();
  const refreshReport = () => {
    queryClient.invalidateQueries({ queryKey: queryKeys.report(id) });
    queryClient.invalidateQueries({ queryKey: ['log-entries', id] });
    queryClient.invalidateQueries({ queryKey: ['reports'] });
    queryClient.invalidateQueries({ queryKey: queryKeys.dashboard });
  };
  const rerunAi = useMutation({
    mutationFn: () => reportApi.rerunAi(id),
    onSuccess: refreshReport,
  });
  const reparse = useMutation({
    mutationFn: () => reportApi.reparse(id),
    onSuccess: refreshReport,
  });
  const askAi = useMutation({
    mutationFn: (question: string) => reportApi.ask(id, question),
  });
  return { rerunAi, reparse, askAi };
}
