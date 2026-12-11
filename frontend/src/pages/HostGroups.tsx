import { useState } from 'react';
import { Button, Form, Input, Modal, Popconfirm, Space, Table, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useHostGroupMutations, useHostGroups } from '../api/hooks';
import { errorMessage } from '../api/client';
import type { HostGroup } from '../api/types';

interface GroupFormValues {
  name: string;
  description?: string;
}

export default function HostGroups() {
  const { data: groups = [], isLoading } = useHostGroups();
  const { create, update, remove } = useHostGroupMutations();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<HostGroup | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<GroupFormValues>();

  function openCreate() {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  }

  function openEdit(group: HostGroup) {
    setEditing(group);
    form.setFieldsValue({ name: group.name, description: group.description });
    setModalOpen(true);
  }

  async function handleSubmit() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      if (editing) {
        await update.mutateAsync({ id: editing.id, payload: values });
        message.success('主机组已更新');
      } else {
        await create.mutateAsync(values);
        message.success('主机组已创建');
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
      message.success('主机组已删除');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  const columns: ColumnsType<HostGroup> = [
    { title: 'ID', dataIndex: 'id', width: 80 },
    { title: '名称', dataIndex: 'name' },
    { title: '描述', dataIndex: 'description', render: (value: string) => value || '-' },
    {
      title: '操作',
      key: 'actions',
      width: 160,
      render: (_, record) => (
        <Space>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该主机组？" onConfirm={() => handleDelete(record.id)}>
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
          新建主机组
        </Button>
      </div>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={groups}
        loading={isLoading}
        pagination={false}
      />
      <Modal
        title={editing ? '编辑主机组' : '新建主机组'}
        open={modalOpen}
        onOk={handleSubmit}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="name"
            label="名称"
            rules={[{ required: true, message: '请输入名称' }]}
          >
            <Input placeholder="主机组名称" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={3} placeholder="可选" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
