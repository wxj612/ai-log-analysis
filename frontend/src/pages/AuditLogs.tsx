import { useState } from 'react';
import { Select, Space, Table, Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useAuditLogs } from '../api/hooks';
import { formatTime } from '../utils/format';
import type { AuditLog } from '../api/types';

const LIMIT_OPTIONS = [50, 100, 200].map((value) => ({ value, label: String(value) }));

export default function AuditLogs() {
  const [limit, setLimit] = useState(100);
  const { data: logs = [], isLoading } = useAuditLogs(limit);

  const columns: ColumnsType<AuditLog> = [
    {
      title: '时间',
      dataIndex: 'created_at',
      width: 180,
      render: (value: string) => formatTime(value),
    },
    { title: '操作', dataIndex: 'action' },
    { title: '对象类型', dataIndex: 'target_type', render: (value: string) => <Tag>{value}</Tag> },
    { title: '对象 ID', dataIndex: 'target_id' },
  ];

  return (
    <>
      <Space style={{ marginBottom: 16 }}>
        <span>条数：</span>
        <Select
          style={{ width: 120 }}
          value={limit}
          onChange={(value) => setLimit(value)}
          options={LIMIT_OPTIONS}
        />
      </Space>
      <Table rowKey="id" columns={columns} dataSource={logs} loading={isLoading} />
    </>
  );
}
