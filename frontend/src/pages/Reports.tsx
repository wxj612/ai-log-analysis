import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  Button,
  Card,
  Divider,
  Form,
  Input,
  InputNumber,
  Modal,
  Progress,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  queryKeys,
  useHostGroups,
  useHosts,
  useLogSources,
  useReportMutations,
  useReports,
  useTask,
  useTaskMutations,
} from '../api/hooks';
import { reportApi, taskApi } from '../api/endpoints';
import { errorMessage } from '../api/client';
import { subscribeTaskProgress } from '../api/stream';
import {
  AiStatusTag,
  HostResultStatusTag,
  isTerminalTaskStatus,
  LevelTag,
  TaskStatusTag,
} from '../components/StatusTag';
import { formatTime } from '../utils/format';
import { parseJsonArray } from '../utils/json';
import type {
  AbnormalPattern,
  CollectionTaskCreate,
  LogEntry,
  PatternDiffItem,
  ReportDetail as ReportDetailType,
  ReportListItem,
  TaskProgressItem,
} from '../api/types';

const LEVEL_OPTIONS = ['DEBUG', 'INFO', 'WARN', 'ERROR', 'FATAL'].map((value) => ({ value, label: value }));

const QUICK_QUESTIONS = [
  '给出排查该故障的具体 Linux 诊断命令',
  '分析这些异常模式之间是否存在因果或级联关系',
  '如何验证修复措施是否已经生效？',
];

function TaskProgressModal({
  taskId,
  onClose,
  onViewReport,
}: {
  taskId: number | null;
  onClose: () => void;
  onViewReport: (reportId: number) => void;
}) {
  const queryClient = useQueryClient();
  const [items, setItems] = useState<TaskProgressItem[]>([]);
  const [linkedReportId, setLinkedReportId] = useState<number | null>(null);
  const { data: task } = useTask(taskId ?? undefined, taskId ? 1500 : false);

  useEffect(() => {
    if (!taskId) {
      setItems([]);
      setLinkedReportId(null);
      return undefined;
    }
    void taskApi.reportId(taskId).then((res) => setLinkedReportId(res.report_id)).catch(() => undefined);
    const unsubscribe = subscribeTaskProgress(taskId, {
      onItems: (next) => setItems(next),
    });
    return () => unsubscribe();
  }, [taskId]);

  useEffect(() => {
    if (task && isTerminalTaskStatus(task.status)) {
      queryClient.invalidateQueries({ queryKey: ['reports'] });
      queryClient.invalidateQueries({ queryKey: queryKeys.dashboard });
      if (taskId) {
        void taskApi.reportId(taskId).then((res) => setLinkedReportId(res.report_id)).catch(() => undefined);
      }
    }
  }, [task, taskId, queryClient]);

  const finishedCount = items.filter((i) => i.status !== 'pending' && i.status !== 'running').length;
  const totalCount = Math.max(items.length, task?.total_hosts ?? 0);
  const percent = isTerminalTaskStatus(task?.status)
    ? 100
    : totalCount > 0
      ? Math.min(95, Math.round((finishedCount / totalCount) * 85))
      : 20;

  const hostCols: ColumnsType<TaskProgressItem> = [
    { title: '主机', dataIndex: 'host_name', width: 150 },
    { title: '采集状态', key: 'status', width: 110, render: (_, r) => <HostResultStatusTag status={r.status} /> },
    { title: '拉取行数', dataIndex: 'line_count', width: 100 },
    { title: '耗时(ms)', dataIndex: 'duration_ms', width: 100 },
    { title: '错误信息', dataIndex: 'error_message', ellipsis: true, render: (v: string) => v || '-' },
  ];

  return (
    <Modal
      title={`采集任务实时进度 ${taskId ? `#${taskId}` : ''}`}
      open={!!taskId}
      width={720}
      onCancel={onClose}
      footer={[
        <Button key="close" onClick={onClose}>
          后台运行 / 关闭
        </Button>,
        linkedReportId ? (
          <Button
            key="report"
            type="primary"
            onClick={() => {
              onClose();
              onViewReport(linkedReportId);
            }}
          >
            查看分析报告 #{linkedReportId}
          </Button>
        ) : null,
      ]}
    >
      <Space direction="vertical" style={{ width: '100%' }} size="middle">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <Space>
            <span>当前阶段：</span>
            <TaskStatusTag status={task?.status ?? 'pending'} />
          </Space>
          <Typography.Text type="secondary">
            已完成主机：{finishedCount} / {totalCount}
          </Typography.Text>
        </div>
        <Progress
          percent={percent}
          status={task?.status === 'failed' ? 'exception' : isTerminalTaskStatus(task?.status) ? 'success' : 'active'}
        />
        {task?.error_message && <Alert type="error" showIcon message={task.error_message} />}
        <Table rowKey="host_id" columns={hostCols} dataSource={items} size="small" pagination={false} />
      </Space>
    </Modal>
  );
}

function ReportsList() {
  const navigate = useNavigate();
  const { data: groups = [] } = useHostGroups();
  const { data: sources = [] } = useLogSources();
  const [groupId, setGroupId] = useState<number | undefined>(undefined);
  const { data: reports = [], isLoading } = useReports(groupId);
  const { create } = useTaskMutations();
  const [submitting, setSubmitting] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [activeTaskId, setActiveTaskId] = useState<number | null>(null);
  const [form] = Form.useForm<CollectionTaskCreate>();
  const selectedSourceId = Form.useWatch('source_id', form);
  const selectedSource = sources.find((source) => source.id === selectedSourceId);
  const { data: hosts = [] } = useHosts(selectedSource?.group_id);

  async function handleCreateTask() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      const createdTask = await create.mutateAsync(values);
      setModalOpen(false);
      setActiveTaskId(createdTask.id);
    } catch (error) {
      if (error instanceof Error) {
        message.error(errorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  }

  const columns: ColumnsType<ReportListItem> = [
    { title: 'ID', dataIndex: 'id', width: 80 },
    { title: '主机组', dataIndex: 'group_name' },
    { title: '日志源', dataIndex: 'source_name' },
    {
      title: '异常模式数',
      dataIndex: 'pattern_count',
      width: 110,
      render: (val: number) => (val > 0 ? <Tag color="volcano">{val} 项</Tag> : <Tag color="green">0</Tag>),
    },
    { title: '任务状态', key: 'task_status', render: (_, record) => <TaskStatusTag status={record.task_status} /> },
    { title: 'AI 状态', key: 'ai_status', render: (_, record) => <AiStatusTag status={record.ai_status} /> },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      render: (value: string) => formatTime(value),
    },
    {
      title: '操作',
      key: 'actions',
      width: 100,
      render: (_, record) => (
        <Button size="small" type="link" onClick={() => navigate(`/reports/${record.id}`)}>
          查看详情
        </Button>
      ),
    },
  ];

  return (
    <>
      <Space style={{ marginBottom: 16 }} wrap>
        <span>主机组：</span>
        <Select
          allowClear
          placeholder="全部主机组"
          style={{ width: 220 }}
          value={groupId}
          onChange={(value) => setGroupId(value)}
          options={groups.map((group) => ({ value: group.id, label: group.name }))}
        />
        <Button type="primary" onClick={() => setModalOpen(true)}>
          发起采集
        </Button>
      </Space>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={reports}
        loading={isLoading}
        onRow={(record) => ({ onClick: () => navigate(`/reports/${record.id}`), style: { cursor: 'pointer' } })}
      />
      <Modal
        title="发起采集"
        open={modalOpen}
        onOk={handleCreateTask}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{ scope_lines: 2000, scope_minutes: 0 }}
        >
          <Form.Item name="source_id" label="日志源" rules={[{ required: true, message: '请选择日志源' }]}>
            <Select
              placeholder="选择日志源"
              options={sources.map((source) => ({ value: source.id, label: source.name }))}
              onChange={(val) => {
                const src = sources.find((s) => s.id === val);
                form.setFieldsValue({
                  host_ids: [],
                  scope_lines: src?.scope_lines ?? 2000,
                  scope_minutes: src?.scope_minutes ?? 0,
                });
              }}
            />
          </Form.Item>
          <Form.Item name="host_ids" label="采集主机" extra="不选则采集该组全部主机；只选一台即为单主机采集">
            <Select
              mode="multiple"
              allowClear
              disabled={!selectedSource}
              placeholder={selectedSource ? '不选则采集该组全部主机' : '请先选择日志源'}
              options={hosts.map((host) => ({ value: host.id, label: `${host.name} (${host.address})` }))}
            />
          </Form.Item>
          <Form.Item name="scope_lines" label="采集行数上限">
            <InputNumber min={1} max={200000} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            name="scope_minutes"
            label="采集时间窗口（分钟）"
            extra="填 0 表示不限时间窗口（仅按行数拉取）；大于 0 则仅保留最近 N 分钟内的日志"
          >
            <InputNumber min={0} max={10080} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      <TaskProgressModal
        taskId={activeTaskId}
        onClose={() => setActiveTaskId(null)}
        onViewReport={(repId) => navigate(`/reports/${repId}`)}
      />
    </>
  );
}

function ReportDetail({ reportId }: { reportId: number }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: report, isLoading } = useQuery({
    queryKey: queryKeys.report(reportId),
    queryFn: () => reportApi.detail(reportId),
    refetchInterval: (query) => {
      const detail = query.state.data as ReportDetailType | undefined;
      if (detail?.task?.status && !isTerminalTaskStatus(detail.task.status)) {
        return 2500;
      }
      return false;
    },
  });
  const { rerunAi, reparse, askAi } = useReportMutations(reportId);
  const { retryFailed } = useTaskMutations();

  const [keyword, setKeyword] = useState('');
  const [level, setLevel] = useState<string | undefined>(undefined);
  const [hostIdFilter, setHostIdFilter] = useState<number | undefined>(undefined);
  const [parsedFilter, setParsedFilter] = useState<string | undefined>(undefined);
  const [sortOrder, setSortOrder] = useState<'desc' | 'asc'>('desc');

  const [appliedKeyword, setAppliedKeyword] = useState('');
  const [appliedLevel, setAppliedLevel] = useState<string | undefined>(undefined);
  const [appliedHostId, setAppliedHostId] = useState<number | undefined>(undefined);
  const [appliedParsed, setAppliedParsed] = useState<string | undefined>(undefined);

  const [samplesModal, setSamplesModal] = useState<AbnormalPattern | null>(null);
  const [diffOpen, setDiffOpen] = useState(false);

  const [question, setQuestion] = useState('');
  const [qaHistory, setQaHistory] = useState<Array<{ q: string; a: string }>>([]);

  const { data: logEntries = [], isLoading: entriesLoading } = useQuery({
    queryKey: queryKeys.logEntries(reportId, appliedKeyword, appliedLevel ?? '', appliedHostId, appliedParsed, sortOrder),
    queryFn: () =>
      reportApi.logEntries(reportId, {
        keyword: appliedKeyword,
        level: appliedLevel,
        host_id: appliedHostId,
        is_parsed: appliedParsed === undefined ? undefined : appliedParsed === 'true',
        order: sortOrder,
      }),
    enabled: !!report,
  });

  const { data: diffData, isLoading: diffLoading } = useQuery({
    queryKey: queryKeys.reportDiff(reportId),
    queryFn: () => reportApi.diff(reportId),
    enabled: diffOpen,
  });

  async function handleExport() {
    try {
      const blob = await reportApi.exportMarkdown(reportId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `report-${reportId}.md`;
      link.click();
      URL.revokeObjectURL(url);
      message.success('报告已导出');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleRerunAi() {
    try {
      await rerunAi.mutateAsync();
      message.success('已完成重新 AI 分析');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleReparse() {
    try {
      const stats = await reparse.mutateAsync();
      message.success(
        `重新解析完成：共 ${stats.total_entries} 条日志，命中规则 ${stats.parsed_entries} 条，聚类异常模式 ${stats.pattern_count} 项`,
      );
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleRetryFailed() {
    if (!report) return;
    try {
      await retryFailed.mutateAsync(report.task_id);
      queryClient.invalidateQueries({ queryKey: queryKeys.report(reportId) });
      message.success('已触发失败主机重新采集');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleAsk(promptText?: string) {
    const q = (promptText ?? question).trim();
    if (!q) {
      message.warning('请输入要追问的问题');
      return;
    }
    try {
      const res = await askAi.mutateAsync(q);
      setQaHistory((prev) => [...prev, { q, a: res.answer }]);
      if (!promptText) {
        setQuestion('');
      }
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  if (isLoading || !report) {
    return <Typography>加载中...</Typography>;
  }

  const hasFailedHosts = report.host_results?.some((h) => h.status !== 'success' && h.status !== 'pending' && h.status !== 'running');

  const patternColumns: ColumnsType<AbnormalPattern> = [
    { title: '模板', dataIndex: 'template', ellipsis: true },
    { title: '级别', key: 'level', width: 90, render: (_, record) => <LevelTag level={record.level} /> },
    { title: '次数', dataIndex: 'count', width: 90 },
    { title: '主机数', dataIndex: 'host_count', width: 90 },
    {
      title: '首次出现',
      dataIndex: 'first_seen',
      width: 170,
      render: (value: string | null) => formatTime(value),
    },
    {
      title: '最近出现',
      dataIndex: 'last_seen',
      width: 170,
      render: (value: string | null) => formatTime(value),
    },
    {
      title: '突增',
      dataIndex: 'is_burst',
      width: 80,
      render: (value: boolean) => (value ? <Tag color="red">突增</Tag> : '-'),
    },
    {
      title: '样本',
      key: 'samples',
      width: 80,
      render: (_, record) => (
        <Button size="small" type="link" onClick={() => setSamplesModal(record)}>
          查看
        </Button>
      ),
    },
  ];

  const hostResultColumns: ColumnsType<TaskProgressItem> = [
    { title: '主机', dataIndex: 'host_name', width: 160 },
    { title: '状态', key: 'status', width: 110, render: (_, r) => <HostResultStatusTag status={r.status} /> },
    { title: '采集行数', dataIndex: 'line_count', width: 110 },
    { title: '耗时(ms)', dataIndex: 'duration_ms', width: 110 },
    { title: '异常说明', dataIndex: 'error_message', render: (v: string) => v || '-' },
  ];

  const entryColumns: ColumnsType<LogEntry> = [
    {
      title: '时间',
      dataIndex: 'ts',
      width: 175,
      render: (value: string | null) => formatTime(value),
    },
    { title: '级别', key: 'level', width: 85, render: (_, record) => <LevelTag level={record.level} /> },
    { title: '主机', dataIndex: 'host_name', width: 130, ellipsis: true },
    { title: '来源', dataIndex: 'source', width: 150, ellipsis: true, render: (v: string) => v || '-' },
    {
      title: '消息',
      dataIndex: 'message',
      render: (value: string) => <span style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{value}</span>,
    },
    {
      title: '解析',
      dataIndex: 'is_parsed',
      width: 72,
      render: (value: boolean) => (value ? <Tag color="green">是</Tag> : <Tag>否</Tag>),
    },
  ];

  const diffColumns: ColumnsType<PatternDiffItem> = [
    { title: '级别', key: 'level', width: 85, render: (_, r) => <LevelTag level={r.level} /> },
    { title: '异常模板', dataIndex: 'template', ellipsis: true },
    { title: '上次次数', dataIndex: 'previous_count', width: 95 },
    { title: '本次次数', dataIndex: 'current_count', width: 95 },
    {
      title: '变化量',
      dataIndex: 'delta',
      width: 95,
      render: (d: number) => (
        <Tag color={d > 0 ? 'red' : 'green'}>{d > 0 ? `+${d}` : String(d)}</Tag>
      ),
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: '100%' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <Space wrap>
          <Button onClick={() => navigate('/reports')}>返回列表</Button>
          <Typography.Text strong>
            报告 #{report.id}
            {report.group_name ? ` · ${report.group_name}` : ''}
            {report.source_name ? ` / ${report.source_name}` : ''}
          </Typography.Text>
          {report.source_path && <Tag>{report.source_path}</Tag>}
          {report.rule_name && <Tag color="geekblue">规则：{report.rule_name}</Tag>}
          {report.task?.status && <TaskStatusTag status={report.task.status} />}
          <AiStatusTag status={report.ai_status} />
        </Space>
        <Space wrap>
          <Button loading={reparse.isPending} onClick={handleReparse}>
            重新解析日志
          </Button>
          {hasFailedHosts && (
            <Button danger loading={retryFailed.isPending} onClick={handleRetryFailed}>
              失败主机重试
            </Button>
          )}
          <Button onClick={() => setDiffOpen(true)}>
            {report.previous_report_id ? `对比上次报告 (#${report.previous_report_id})` : '巡检差异对比'}
          </Button>
          <Button loading={rerunAi.isPending} onClick={handleRerunAi}>
            重新 AI 分析
          </Button>
          <Button type="primary" ghost onClick={handleExport}>
            导出 Markdown
          </Button>
        </Space>
      </div>

      {report.task?.error_message && <Alert type="error" showIcon message={`采集任务错误信息：${report.task.error_message}`} />}

      {report.host_results && report.host_results.length > 0 && (
        <Card title={`主机采集明细（共 ${report.host_results.length} 台）`} size="small">
          <Table
            rowKey="host_id"
            columns={hostResultColumns}
            dataSource={report.host_results}
            pagination={false}
            size="small"
          />
        </Card>
      )}

      <Card title="AI 根因推断与故障追问">
        <Space direction="vertical" style={{ width: '100%' }}>
          <div>
            置信度：
            <Progress
              percent={Math.round((report.confidence ?? 0) * 100)}
              style={{ maxWidth: 480, display: 'inline-block', marginLeft: 8 }}
            />
          </div>
          <Typography.Title level={5}>根因推断</Typography.Title>
          <Typography.Paragraph>{report.root_cause || '-'}</Typography.Paragraph>
          <Typography.Title level={5}>处置建议</Typography.Title>
          {parseJsonArray(report.suggestions).length > 0 ? (
            <ul>
              {parseJsonArray(report.suggestions).map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          ) : (
            <Typography.Text type="secondary">暂无建议</Typography.Text>
          )}

          <Divider style={{ margin: '12px 0' }} />
          <Typography.Title level={5} style={{ marginTop: 0 }}>
            AI 交互式故障追问
          </Typography.Title>
          <Space wrap style={{ marginBottom: 8 }}>
            <Typography.Text type="secondary">快捷提问：</Typography.Text>
            {QUICK_QUESTIONS.map((q) => (
              <Tag
                key={q}
                color="processing"
                style={{ cursor: 'pointer' }}
                onClick={() => {
                  if (!askAi.isPending) {
                    void handleAsk(q);
                  }
                }}
              >
                {q}
              </Tag>
            ))}
          </Space>
          {qaHistory.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginBottom: 12 }}>
              {qaHistory.map((item, idx) => (
                <div
                  key={idx}
                  style={{ background: '#fafafa', border: '1px solid #f0f0f0', borderRadius: 8, padding: 12 }}
                >
                  <Typography.Text strong style={{ color: '#1677ff' }}>
                    问：{item.q}
                  </Typography.Text>
                  <pre
                    style={{
                      margin: '8px 0 0',
                      whiteSpace: 'pre-wrap',
                      wordBreak: 'break-word',
                      fontFamily: 'inherit',
                    }}
                  >
                    {item.a}
                  </pre>
                </div>
              ))}
            </div>
          )}
          <Space.Compact style={{ width: '100%' }}>
            <Input
              placeholder="针对当前报告的异常模式继续追问（如：为什么会出现 403/502？给我排查命令）"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onPressEnter={() => void handleAsk()}
              disabled={askAi.isPending}
            />
            <Button type="primary" loading={askAi.isPending} onClick={() => void handleAsk()}>
              发送追问
            </Button>
          </Space.Compact>
        </Space>
      </Card>

      <Card title={`异常模式（共 ${report.patterns.length} 项）`}>
        <Table
          rowKey="id"
          columns={patternColumns}
          dataSource={report.patterns}
          pagination={false}
          size="small"
        />
      </Card>

      <Card title="日志检索">
        <Space style={{ marginBottom: 16 }} wrap>
          <Input.Search
            placeholder="关键词（不区分大小写）"
            allowClear
            style={{ width: 240 }}
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
            onSearch={(value) => {
              setAppliedKeyword(value);
              setAppliedLevel(level);
              setAppliedHostId(hostIdFilter);
              setAppliedParsed(parsedFilter);
            }}
          />
          <Select
            allowClear
            placeholder="级别"
            style={{ width: 130 }}
            value={level}
            onChange={(value) => setLevel(value)}
            options={LEVEL_OPTIONS}
          />
          <Select
            allowClear
            placeholder="全部主机"
            style={{ width: 170 }}
            value={hostIdFilter}
            onChange={(value) => setHostIdFilter(value)}
            options={(report.host_results ?? []).map((h) => ({ value: h.host_id, label: h.host_name }))}
          />
          <Select
            allowClear
            placeholder="解析状态"
            style={{ width: 130 }}
            value={parsedFilter}
            onChange={(value) => setParsedFilter(value)}
            options={[
              { value: 'true', label: '已解析 (是)' },
              { value: 'false', label: '未解析 (否)' },
            ]}
          />
          <Select
            style={{ width: 145 }}
            value={sortOrder}
            onChange={(value) => setSortOrder(value)}
            options={[
              { value: 'desc', label: '时间：最新优先' },
              { value: 'asc', label: '时间：最早优先' },
            ]}
          />
          <Button
            type="primary"
            onClick={() => {
              setAppliedKeyword(keyword);
              setAppliedLevel(level);
              setAppliedHostId(hostIdFilter);
              setAppliedParsed(parsedFilter);
            }}
          >
            搜索
          </Button>
        </Space>
        <Table
          rowKey="id"
          columns={entryColumns}
          dataSource={logEntries}
          loading={entriesLoading}
          size="small"
          pagination={{ pageSize: 50 }}
        />
      </Card>

      <Modal
        title="样本日志"
        open={!!samplesModal}
        width={720}
        onCancel={() => setSamplesModal(null)}
        footer={null}
      >
        <pre style={{ maxHeight: 420, overflow: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>
          {samplesModal ? parseJsonArray(samplesModal.samples).join('\n\n') : ''}
        </pre>
      </Modal>

      <Modal
        title={
          diffData?.previous_report_id
            ? `报告差异对比：当前 #${reportId} vs 上次 #${diffData.previous_report_id}`
            : `报告差异对比：当前 #${reportId}（无更早历史报告）`
        }
        open={diffOpen}
        width={820}
        onCancel={() => setDiffOpen(false)}
        footer={[
          diffData?.previous_report_id ? (
            <Button
              key="prev"
              onClick={() => {
                const prevId = diffData.previous_report_id;
                setDiffOpen(false);
                if (prevId) navigate(`/reports/${prevId}`);
              }}
            >
              跳转上次报告 #{diffData.previous_report_id}
            </Button>
          ) : null,
          <Button key="close" type="primary" onClick={() => setDiffOpen(false)}>
            关闭
          </Button>,
        ]}
      >
        <Tabs
          items={[
            {
              key: 'new',
              label: `新增异常 (${diffData?.new_patterns.length ?? 0})`,
              children: (
                <Table
                  rowKey="template"
                  columns={diffColumns}
                  dataSource={diffData?.new_patterns ?? []}
                  loading={diffLoading}
                  size="small"
                  pagination={{ pageSize: 8 }}
                />
              ),
            },
            {
              key: 'surged',
              label: `次数增长/突增 (${diffData?.surged_patterns.length ?? 0})`,
              children: (
                <Table
                  rowKey="template"
                  columns={diffColumns}
                  dataSource={diffData?.surged_patterns ?? []}
                  loading={diffLoading}
                  size="small"
                  pagination={{ pageSize: 8 }}
                />
              ),
            },
            {
              key: 'resolved',
              label: `已消除异常 (${diffData?.resolved_patterns.length ?? 0})`,
              children: (
                <Table
                  rowKey="template"
                  columns={diffColumns}
                  dataSource={diffData?.resolved_patterns ?? []}
                  loading={diffLoading}
                  size="small"
                  pagination={{ pageSize: 8 }}
                />
              ),
            },
          ]}
        />
      </Modal>
    </Space>
  );
}

export default function Reports() {
  const { id } = useParams();
  if (id) {
    return <ReportDetail reportId={Number(id)} />;
  }
  return <ReportsList />;
}
