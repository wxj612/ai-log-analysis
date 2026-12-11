import { useState } from 'react';
import { Button, Form, Input, Modal, Popconfirm, Select, Space, Switch, Table, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useLogSources, useScheduleMutations, useSchedules } from '../api/hooks';
import { errorMessage } from '../api/client';
import { formatTime } from '../utils/format';
import type { Schedule, ScheduleCreate } from '../api/types';

interface ScheduleFormValues extends ScheduleCreate {}

export default function Schedules() {
  const { data: sources = [] } = useLogSources();
  const { data: schedules = [], isLoading } = useSchedules();
  const { create, update, remove, trigger } = useScheduleMutations();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Schedule | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<ScheduleFormValues>();

  const sourceName = new Map(sources.map((source) => [source.id, source.name]));

  function openCreate() {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  }

  function openEdit(schedule: Schedule) {
    setEditing(schedule);
    form.setFieldsValue({
      source_id: schedule.source_id,
      name: schedule.name,
      cron_expr: schedule.cron_expr,
      enabled: schedule.enabled,
    });
    setModalOpen(true);
  }

  async function handleSubmit() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      if (editing) {
        await update.mutateAsync({ id: editing.id, payload: values });
        message.success('定时任务已更新');
      } else {
        await create.mutateAsync(values);
        message.success('定时任务已创建');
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
      message.success('定时任务已删除');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleTrigger(id: number) {
    try {
      const res = await trigger.mutateAsync(id);
      message.success(`已立即触发巡检（任务 #${res.task_id}），可前往分析报告查看`);
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  const columns: ColumnsType<Schedule> = [
    { title: '名称', dataIndex: 'name' },
    {
      title: '日志源',
      key: 'source_name',
      render: (_, record) => sourceName.get(record.source_id) ?? record.source_id,
    },
    { title: 'Cron 表达式', dataIndex: 'cron_expr' },
    {
      title: '启用',
      dataIndex: 'enabled',
      width: 90,
      render: (value: boolean, record) => (
        <Switch
          checked={value}
          onChange={(checked) => update.mutate({ id: record.id, payload: { enabled: checked } })}
        />
      ),
    },
    {
      title: '下次触发',
      dataIndex: 'next_fire_at',
      render: (value: string | null) => formatTime(value),
    },
    {
      title: '上次任务',
      dataIndex: 'last_task_id',
      render: (value: number | null) => (value ? `#${value}` : '-'),
    },
    {
      title: '操作',
      key: 'actions',
      width: 230,
      render: (_, record) => (
        <Space>
          <Button
            size="small"
            type="primary"
            ghost
            loading={trigger.isPending && trigger.variables === record.id}
            onClick={() => handleTrigger(record.id)}
          >
            立即执行
          </Button>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该定时任务？" onConfirm={() => handleDelete(record.id)}>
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
          新建定时任务
        </Button>
      </div>
      <Table rowKey="id" columns={columns} dataSource={schedules} loading={isLoading} />
      <Modal
        title={editing ? '编辑定时任务' : '新建定时任务'}
        open={modalOpen}
        onOk={handleSubmit}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form form={form} layout="vertical" initialValues={{ enabled: true }}>
          <Form.Item name="source_id" label="日志源" rules={[{ required: true, message: '请选择日志源' }]}>
            <Select
              placeholder="选择日志源"
              options={sources.map((source) => ({ value: source.id, label: source.name }))}
            />
          </Form.Item>
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="如：每日凌晨巡检" />
          </Form.Item>
          <Form.Item
            name="cron_expr"
            label="Cron 表达式"
            rules={[{ required: true, message: '请输入 Cron 表达式' }]}
          >
            <Input placeholder="0 2 * * *" />
          </Form.Item>
          <Form.Item name="enabled" label="启用" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
