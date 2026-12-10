import { useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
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
  useHostGroups,
  useLogSourceMutations,
  useLogSources,
  useParsingRuleMutations,
  useParsingRules,
} from '../api/hooks';
import { errorMessage } from '../api/client';
import { LevelTag } from '../components/StatusTag';
import { formatTime } from '../utils/format';
import type {
  LogSource,
  LogSourceCreate,
  ParsedPreviewItem,
  ParsingRule,
  ParsingRuleTestResponse,
} from '../api/types';

interface SourceFormValues extends LogSourceCreate {}

interface RuleFormValues {
  code: string;
  name: string;
  kind: string;
  pattern: string;
  timestamp_format?: string;
  level_mapping_text?: string;
  continuation_pattern?: string;
}

const DEFAULT_TEST_SAMPLE = [
  '2026-12-10 18:24:32.711 180009 10.18.13.22 TCP_TUNNEL/200 6976 CONNECT gplog.zijieapi.com:443 - HIER_DIRECT/218.12.78.90 -',
  '1796685324.766 0 172.16.236.16 TCP_DENIED/403 3878 CONNECT 38.244.21.29:8070 - HIER_NONE/- text/html',
].join('\n');

function parseLevelMapping(raw?: string): Record<string, string> {
  const trimmed = (raw ?? '').trim();
  if (!trimmed) {
    return {};
  }
  const parsed = JSON.parse(trimmed);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('级别映射必须是 JSON 对象，例如 {"5": "ERROR", "4": "WARN"}');
  }
  return Object.fromEntries(
    Object.entries(parsed as Record<string, unknown>).map(([k, v]) => [k, String(v)]),
  );
}

function LogSourceTab() {
  const { data: groups = [] } = useHostGroups();
  const { data: rules = [] } = useParsingRules();
  const { data: sources = [], isLoading } = useLogSources();
  const { create, update, remove } = useLogSourceMutations();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<LogSource | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<SourceFormValues>();

  const groupName = useMemo(
    () => new Map(groups.map((group) => [group.id, group.name])),
    [groups],
  );
  const ruleName = useMemo(() => new Map(rules.map((rule) => [rule.id, rule.name])), [rules]);

  function openCreate() {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({ scope_lines: 2000, scope_minutes: 0 });
    setModalOpen(true);
  }

  function openEdit(source: LogSource) {
    setEditing(source);
    form.setFieldsValue({
      group_id: source.group_id,
      rule_id: source.rule_id,
      name: source.name,
      path: source.path,
      scope_lines: source.scope_lines,
      scope_minutes: source.scope_minutes,
    });
    setModalOpen(true);
  }

  async function handleSubmit() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      if (editing) {
        await update.mutateAsync({ id: editing.id, payload: values });
        message.success('日志源已更新');
      } else {
        await create.mutateAsync(values);
        message.success('日志源已创建');
      }
      setModalOpen(false);
    } catch (error) {
      if (error instanceof Error) {
        message.error(errorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id: number) {
    try {
      await remove.mutateAsync(id);
      message.success('日志源已删除');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  const columns: ColumnsType<LogSource> = [
    { title: '名称', dataIndex: 'name' },
    { title: '主机组', key: 'group_name', render: (_, record) => groupName.get(record.group_id) ?? record.group_id },
    { title: '路径', dataIndex: 'path' },
    { title: '解析规则', key: 'rule_name', render: (_, record) => ruleName.get(record.rule_id) ?? record.rule_id },
    { title: '行数范围', dataIndex: 'scope_lines' },
    {
      title: '时间窗口',
      dataIndex: 'scope_minutes',
      render: (val: number) => (val > 0 ? `最近 ${val} 分钟` : '不限（按行数）'),
    },
    {
      title: '操作',
      key: 'actions',
      width: 160,
      render: (_, record) => (
        <Space>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该日志源？" onConfirm={() => handleDelete(record.id)}>
            <Button size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <>
      <div style={{ marginBottom: 16 }}>
        <Button type="primary" onClick={openCreate}>
          新建日志源
        </Button>
      </div>
      <Table rowKey="id" columns={columns} dataSource={sources} loading={isLoading} />
      <Modal
        title={editing ? '编辑日志源' : '新建日志源'}
        open={modalOpen}
        onOk={handleSubmit}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="group_id" label="主机组" rules={[{ required: true, message: '请选择主机组' }]}>
            <Select
              placeholder="选择主机组"
              options={groups.map((group) => ({ value: group.id, label: group.name }))}
            />
          </Form.Item>
          <Form.Item name="rule_id" label="解析规则" rules={[{ required: true, message: '请选择解析规则' }]}>
            <Select
              placeholder="选择解析规则"
              options={rules.map((rule) => ({ value: rule.id, label: rule.name }))}
            />
          </Form.Item>
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="日志源名称" />
          </Form.Item>
          <Form.Item name="path" label="日志路径" rules={[{ required: true, message: '请输入路径' }]}>
            <Input placeholder="/var/log/messages" />
          </Form.Item>
          <Form.Item name="scope_lines" label="默认采集行数">
            <InputNumber min={1} max={200000} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            name="scope_minutes"
            label="采集时间窗口（分钟）"
            extra="填 0 表示不限制时间窗口（仅按行数拉取）；大于 0 则按日志时间戳过滤最近 N 分钟"
          >
            <InputNumber min={0} max={10080} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

function ParsingRulesTab() {
  const { data: rules = [], isLoading } = useParsingRules();
  const { create, update, remove, test } = useParsingRuleMutations();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ParsingRule | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<RuleFormValues>();

  const [playgroundOpen, setPlaygroundOpen] = useState(false);
  const [sampleText, setSampleText] = useState(DEFAULT_TEST_SAMPLE);
  const [testResult, setTestResult] = useState<ParsingRuleTestResponse | null>(null);
  const [testForm] = Form.useForm<RuleFormValues>();
  const ruleKind = Form.useWatch('kind', form);
  const testKind = Form.useWatch('kind', testForm);

  function openCreate(template?: ParsingRule) {
    setEditing(null);
    form.resetFields();
    if (template) {
      form.setFieldsValue({
        code: `${template.code}_custom`,
        name: `${template.name}（自定义）`,
        kind: template.kind,
        pattern: template.pattern,
        timestamp_format: template.timestamp_format,
        level_mapping_text: template.level_mapping || '{}',
        continuation_pattern: template.continuation_pattern,
      });
    } else {
      form.setFieldsValue({
        kind: 'single',
        timestamp_format: 'auto',
        level_mapping_text: '{}',
      });
    }
    setModalOpen(true);
  }

  function openEdit(rule: ParsingRule) {
    setEditing(rule);
    form.setFieldsValue({
      code: rule.code,
      name: rule.name,
      kind: rule.kind,
      pattern: rule.pattern,
      timestamp_format: rule.timestamp_format,
      level_mapping_text: rule.level_mapping || '{}',
      continuation_pattern: rule.continuation_pattern,
    });
    setModalOpen(true);
  }

  function openPlayground(rule?: ParsingRule) {
    const target = rule ?? rules.find((r) => r.code === 'squid_access') ?? rules[0];
    testForm.resetFields();
    if (target) {
      testForm.setFieldsValue({
        kind: target.kind,
        pattern: target.pattern,
        timestamp_format: target.timestamp_format,
        level_mapping_text: target.level_mapping || '{}',
        continuation_pattern: target.continuation_pattern,
      });
    } else {
      testForm.setFieldsValue({ kind: 'single', timestamp_format: 'auto', level_mapping_text: '{}' });
    }
    setTestResult(null);
    setPlaygroundOpen(true);
  }

  async function handleSaveRule() {
    try {
      const values = await form.validateFields();
      let levelMapping: Record<string, string> = {};
      try {
        levelMapping = parseLevelMapping(values.level_mapping_text);
      } catch (err) {
        message.error(err instanceof Error ? err.message : '级别映射 JSON 解析失败');
        return;
      }
      setSubmitting(true);
      if (editing) {
        await update.mutateAsync({
          id: editing.id,
          payload: {
            name: values.name,
            kind: values.kind,
            pattern: values.pattern,
            timestamp_format: values.timestamp_format ?? '',
            level_mapping: levelMapping,
            continuation_pattern: values.continuation_pattern ?? '',
          },
        });
        message.success('解析规则已更新');
      } else {
        await create.mutateAsync({
          code: values.code.trim(),
          name: values.name.trim(),
          kind: values.kind,
          pattern: values.pattern,
          timestamp_format: values.timestamp_format ?? '',
          level_mapping: levelMapping,
          continuation_pattern: values.continuation_pattern ?? '',
        });
        message.success('自定义解析规则已创建');
      }
      setModalOpen(false);
    } catch (error) {
      if (error instanceof Error) {
        message.error(errorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRunTest() {
    try {
      const values = await testForm.validateFields();
      if (!sampleText.trim()) {
        message.warning('请粘贴至少一行样例日志');
        return;
      }
      let levelMapping: Record<string, string> = {};
      try {
        levelMapping = parseLevelMapping(values.level_mapping_text);
      } catch (err) {
        message.error(err instanceof Error ? err.message : '级别映射 JSON 解析失败');
        return;
      }
      const res = await test.mutateAsync({
        kind: values.kind,
        pattern: values.pattern,
        timestamp_format: values.timestamp_format ?? '',
        level_mapping: levelMapping,
        continuation_pattern: values.continuation_pattern ?? '',
        sample_text: sampleText,
      });
      setTestResult(res);
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleDeleteRule(id: number) {
    try {
      await remove.mutateAsync(id);
      message.success('解析规则已删除');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  const columns: ColumnsType<ParsingRule> = [
    { title: '标识', dataIndex: 'code', width: 140 },
    { title: '名称', dataIndex: 'name', width: 180 },
    {
      title: '类型',
      dataIndex: 'kind',
      width: 100,
      render: (value: string) => <Tag color={value === 'multiline' ? 'geekblue' : 'default'}>{value}</Tag>,
    },
    { title: '正则', dataIndex: 'pattern', ellipsis: true },
    { title: '时间格式', dataIndex: 'timestamp_format', width: 140 },
    {
      title: '内置',
      dataIndex: 'is_builtin',
      width: 80,
      render: (value: boolean) => (value ? <Tag color="green">是</Tag> : <Tag>自定义</Tag>),
    },
    {
      title: '操作',
      key: 'actions',
      width: 240,
      render: (_, record) => (
        <Space size={4}>
          <Button size="small" type="link" onClick={() => openPlayground(record)}>
            调试
          </Button>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Button size="small" onClick={() => openCreate(record)}>
            复制
          </Button>
          {!record.is_builtin && (
            <Popconfirm title="确认删除该自定义规则？" onConfirm={() => handleDeleteRule(record.id)}>
              <Button size="small" danger>
                删除
              </Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  const previewColumns: ColumnsType<ParsedPreviewItem> = [
    {
      title: '匹配',
      dataIndex: 'is_parsed',
      width: 72,
      render: (v: boolean) => (v ? <Tag color="green">成功</Tag> : <Tag color="red">未命中</Tag>),
    },
    {
      title: '提取时间',
      dataIndex: 'ts',
      width: 170,
      render: (v: string | null) => formatTime(v),
    },
    {
      title: '级别',
      key: 'level',
      width: 85,
      render: (_, r) => <LevelTag level={r.level} />,
    },
    { title: '来源 (source)', dataIndex: 'source', width: 140 },
    {
      title: '消息正文 (message)',
      dataIndex: 'message',
      render: (v: string) => <span style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{v}</span>,
    },
  ];

  return (
    <>
      <Space style={{ marginBottom: 16 }}>
        <Button type="primary" onClick={() => openCreate()}>
          新建解析规则
        </Button>
        <Button onClick={() => openPlayground()}>在线正则调试器</Button>
      </Space>
      <Table rowKey="id" columns={columns} dataSource={rules} loading={isLoading} pagination={false} />

      <Modal
        title={editing ? `编辑解析规则：${editing.name}` : '新建自定义解析规则'}
        open={modalOpen}
        width={680}
        onOk={handleSaveRule}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form form={form} layout="vertical">
          <Space style={{ width: '100%' }} size="middle">
            <Form.Item
              name="code"
              label="规则标识"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请输入唯一标识（英文/下划线）' }]}
            >
              <Input disabled={!!editing} placeholder="如 custom_nginx" />
            </Form.Item>
            <Form.Item
              name="name"
              label="规则名称"
              style={{ flex: 1 }}
              rules={[{ required: true, message: '请输入规则名称' }]}
            >
              <Input placeholder="如 自定义网关日志" />
            </Form.Item>
            <Form.Item name="kind" label="模式" style={{ width: 140 }} rules={[{ required: true }]}>
              <Select
                options={[
                  { value: 'single', label: '单行 (single)' },
                  { value: 'multiline', label: '多行 (multiline)' },
                ]}
              />
            </Form.Item>
          </Space>
          <Form.Item
            name="pattern"
            label="Python 正则表达式（支持命名分组 timestamp / level / status / source / message）"
            rules={[{ required: true, message: '请输入正则表达式' }]}
          >
            <Input.TextArea rows={3} style={{ fontFamily: 'monospace', fontSize: 12 }} />
          </Form.Item>
          {ruleKind === 'multiline' && (
            <Form.Item name="continuation_pattern" label="多行续行正则（如 Java 堆栈缩进/Caused by）">
              <Input style={{ fontFamily: 'monospace', fontSize: 12 }} placeholder="^(?:Caused by:|\s+at\s+)" />
            </Form.Item>
          )}
          <Space style={{ width: '100%' }} size="middle">
            <Form.Item
              name="timestamp_format"
              label="时间戳格式（留空或 auto 自动识别 ISO/Epoch/常见格式）"
              style={{ flex: 1 }}
            >
              <Input placeholder="auto / epoch / %Y-%m-%d %H:%M:%S" />
            </Form.Item>
            <Form.Item name="level_mapping_text" label="级别映射 JSON" style={{ flex: 1 }}>
              <Input style={{ fontFamily: 'monospace' }} placeholder='{"5": "ERROR", "4": "WARN"}' />
            </Form.Item>
          </Space>
        </Form>
      </Modal>

      <Modal
        title="解析规则在线调试器"
        open={playgroundOpen}
        width={900}
        onCancel={() => setPlaygroundOpen(false)}
        footer={[
          <Button key="close" onClick={() => setPlaygroundOpen(false)}>
            关闭
          </Button>,
          <Button key="run" type="primary" loading={test.isPending} onClick={handleRunTest}>
            执行解析测试
          </Button>,
        ]}
      >
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <div>
            <Typography.Text type="secondary" style={{ marginRight: 8 }}>
              快速载入现有规则：
            </Typography.Text>
            <Select
              placeholder="选择规则载入模板"
              style={{ width: 260 }}
              options={rules.map((r) => ({ value: r.id, label: `${r.name} (${r.code})` }))}
              onChange={(id) => {
                const target = rules.find((r) => r.id === id);
                if (target) {
                  testForm.setFieldsValue({
                    kind: target.kind,
                    pattern: target.pattern,
                    timestamp_format: target.timestamp_format,
                    level_mapping_text: target.level_mapping || '{}',
                    continuation_pattern: target.continuation_pattern,
                  });
                }
              }}
            />
          </div>
          <Form form={testForm} layout="vertical">
            <Form.Item name="pattern" label="正则表达式" rules={[{ required: true, message: '请输入正则' }]}>
              <Input.TextArea rows={2} style={{ fontFamily: 'monospace', fontSize: 12 }} />
            </Form.Item>
            <Space style={{ width: '100%' }} size="middle" wrap>
              <Form.Item name="kind" label="模式" style={{ width: 150, marginBottom: 0 }}>
                <Select
                  options={[
                    { value: 'single', label: '单行 (single)' },
                    { value: 'multiline', label: '多行 (multiline)' },
                  ]}
                />
              </Form.Item>
              <Form.Item name="timestamp_format" label="时间格式" style={{ width: 220, marginBottom: 0 }}>
                <Input placeholder="auto / epoch / strptime" />
              </Form.Item>
              <Form.Item name="level_mapping_text" label="级别映射 JSON" style={{ width: 260, marginBottom: 0 }}>
                <Input style={{ fontFamily: 'monospace' }} />
              </Form.Item>
              {testKind === 'multiline' && (
                <Form.Item name="continuation_pattern" label="续行正则" style={{ width: 220, marginBottom: 0 }}>
                  <Input style={{ fontFamily: 'monospace' }} />
                </Form.Item>
              )}
            </Space>
          </Form>
          <div>
            <Typography.Text strong>样例日志文本：</Typography.Text>
            <Input.TextArea
              rows={4}
              value={sampleText}
              onChange={(e) => setSampleText(e.target.value)}
              style={{ fontFamily: 'monospace', fontSize: 12, marginTop: 6 }}
              placeholder="在此粘贴几行真实服务器日志进行测试..."
            />
          </div>
          {testResult && (
            <>
              <Alert
                type={testResult.parsed_entries === testResult.total_entries ? 'success' : 'warning'}
                showIcon
                message={`共解析出 ${testResult.total_entries} 条记录，其中正则命中 ${testResult.parsed_entries} 条，未命中 ${
                  testResult.total_entries - testResult.parsed_entries
                } 条`}
              />
              <Table
                rowKey={(_, idx) => String(idx)}
                columns={previewColumns}
                dataSource={testResult.entries}
                size="small"
                pagination={{ pageSize: 10 }}
              />
            </>
          )}
        </Space>
      </Modal>
    </>
  );
}

export default function LogSources() {
  return (
    <Tabs
      items={[
        { key: 'sources', label: '日志源', children: <LogSourceTab /> },
        { key: 'rules', label: '解析规则与调试', children: <ParsingRulesTab /> },
      ]}
    />
  );
}
