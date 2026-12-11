import { useState } from 'react';
import {
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Radio,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useHostGroups, useHostMutations, useHosts } from '../api/hooks';
import { errorMessage } from '../api/client';
import { HostStatusTag } from '../components/StatusTag';
import type { Host } from '../api/types';

interface HostFormValues {
  group_id: number;
  name: string;
  address: string;
  port?: number;
  username: string;
  credential?: string;
  use_sudo?: boolean;
}

export default function Hosts() {
  const { data: groups = [] } = useHostGroups();
  const [groupId, setGroupId] = useState<number | undefined>(undefined);
  const { data: hosts = [], isLoading } = useHosts(groupId);
  const { create, update, remove, testConnection, batchTest } = useHostMutations(groupId);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Host | null>(null);
  const [credMode, setCredMode] = useState<'password' | 'key'>('password');
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<HostFormValues>();

  function openCreate() {
    setEditing(null);
    setCredMode('password');
    form.resetFields();
    form.setFieldsValue({ group_id: groupId, port: 22, use_sudo: false });
    setModalOpen(true);
  }

  function openEdit(host: Host) {
    setEditing(host);
    setCredMode('password');
    form.setFieldsValue({
      group_id: host.group_id,
      name: host.name,
      address: host.address,
      port: host.port,
      username: host.username,
      credential: '',
      use_sudo: host.use_sudo,
    });
    setModalOpen(true);
  }

  async function handleSubmit() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      const payload = { ...values };
      if (editing && !payload.credential?.trim()) {
        delete payload.credential;
      }
      if (editing) {
        await update.mutateAsync({ id: editing.id, payload });
        message.success('主机已更新');
      } else {
        await create.mutateAsync(payload);
        message.success('主机已创建');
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
      message.success('主机已删除');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleTest(id: number) {
    try {
      const result = await testConnection.mutateAsync(id);
      if (result.ok) {
        message.success(`连接成功：${result.message}（${result.elapsed_ms}ms）`);
      } else {
        message.warning(`连接失败：${result.message}`);
      }
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleBatchTest() {
    try {
      const res = await batchTest.mutateAsync(groupId);
      if (res.total === 0) {
        message.info('当前范围内没有可检测的主机');
      } else {
        message.success(`批量检测完成：共 ${res.total} 台，正常 ${res.ok} 台，失败 ${res.failed} 台`);
      }
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  const columns: ColumnsType<Host> = [
    { title: '名称', dataIndex: 'name' },
    {
      title: '地址',
      key: 'address',
      render: (_, record) => `${record.address}:${record.port}`,
    },
    { title: '用户名', dataIndex: 'username' },
    { title: '状态', key: 'status', render: (_, record) => <HostStatusTag status={record.status} /> },
    {
      title: '提权',
      key: 'use_sudo',
      render: (_, record) => (record.use_sudo ? <Tag color="purple">sudo</Tag> : '-'),
    },
    {
      title: '操作',
      key: 'actions',
      width: 240,
      render: (_, record) => (
        <Space>
          <Button size="small" loading={testConnection.isPending && testConnection.variables === record.id} onClick={() => handleTest(record.id)}>
            测试连接
          </Button>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该主机？" onConfirm={() => handleDelete(record.id)}>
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
        <Button type="primary" onClick={openCreate}>
          新建主机
        </Button>
        <Button loading={batchTest.isPending} onClick={handleBatchTest}>
          批量测试连接
        </Button>
      </Space>
      <Table rowKey="id" columns={columns} dataSource={hosts} loading={isLoading} />
      <Modal
        title={editing ? '编辑主机' : '新建主机'}
        open={modalOpen}
        onOk={handleSubmit}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="group_id"
            label="主机组"
            rules={[{ required: true, message: '请选择主机组' }]}
          >
            <Select
              placeholder="选择主机组"
              options={groups.map((group) => ({ value: group.id, label: group.name }))}
            />
          </Form.Item>
          <Form.Item
            name="name"
            label="名称"
            rules={[{ required: true, message: '请输入名称' }]}
          >
            <Input placeholder="主机名称" />
          </Form.Item>
          <Form.Item
            name="address"
            label="地址"
            rules={[{ required: true, message: '请输入地址' }]}
          >
            <Input placeholder="IP 或域名" />
          </Form.Item>
          <Form.Item name="port" label="端口">
            <InputNumber min={1} max={65535} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            name="username"
            label="SSH 用户名"
            rules={[{ required: true, message: '请输入用户名' }]}
          >
            <Input placeholder="SSH 用户名" />
          </Form.Item>
          <Form.Item label="认证类型" style={{ marginBottom: 8 }}>
            <Radio.Group value={credMode} onChange={(e) => setCredMode(e.target.value)} size="small">
              <Radio.Button value="password">SSH 密码</Radio.Button>
              <Radio.Button value="key">SSH 私钥（PEM / OpenSSH）</Radio.Button>
            </Radio.Group>
          </Form.Item>
          <Form.Item
            name="credential"
            label="凭证"
            extra={editing ? '留空则保留原有凭证；填写新密码或私钥将加密覆盖更新' : '服务端采用 Fernet 加密存储，保存后不可回显明文'}
          >
            {credMode === 'password' ? (
              <Input.Password placeholder={editing ? '留空保留原有密码，输入则更新' : '输入 SSH 登录密码'} />
            ) : (
              <Input.TextArea
                rows={5}
                style={{ fontFamily: 'monospace', fontSize: 12 }}
                placeholder={
                  editing
                    ? '留空保留原有凭证；如需更新请粘贴完整私钥（含 -----BEGIN ... PRIVATE KEY-----）'
                    : '粘贴完整私钥内容（含 -----BEGIN ... PRIVATE KEY-----）'
                }
              />
            )}
          </Form.Item>
          <Form.Item name="use_sudo" label="使用 sudo 提权" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
