import { useNavigate } from 'react-router-dom';
import { Button, Card, Col, Empty, Progress, Row, Space, Statistic, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useDashboardSummary } from '../api/hooks';
import { LevelTag } from '../components/StatusTag';
import type { TopPatternSummary } from '../api/types';

export default function Dashboard() {
  const navigate = useNavigate();
  const { data: summary, isLoading } = useDashboardSummary();

  const maxAbnormal = Math.max(1, ...(summary?.daily_trends.map((d) => d.abnormal_count) ?? [1]));

  const topColumns: ColumnsType<TopPatternSummary> = [
    {
      title: '级别',
      key: 'level',
      width: 90,
      render: (_, record) => <LevelTag level={record.level} />,
    },
    {
      title: '异常模式模板',
      dataIndex: 'template',
      ellipsis: true,
    },
    {
      title: '累计命中',
      dataIndex: 'total_count',
      width: 110,
      render: (val: number) => <Typography.Text strong>{val}</Typography.Text>,
    },
    {
      title: '波及报告数',
      dataIndex: 'report_count',
      width: 110,
    },
    {
      title: '最近报告',
      key: 'action',
      width: 110,
      render: (_, record) => (
        <Button size="small" type="link" onClick={() => navigate(`/reports/${record.latest_report_id}`)}>
          #{record.latest_report_id} 查看
        </Button>
      ),
    },
  ];

  const healthyRate =
    summary && summary.total_hosts > 0 ? Math.round((summary.healthy_hosts / summary.total_hosts) * 100) : 0;

  return (
    <Space direction="vertical" size="large" style={{ width: '100%' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <Typography.Title level={4} style={{ margin: 0 }}>
          运维概览大盘
        </Typography.Title>
        <Space>
          <Button type="primary" onClick={() => navigate('/reports')}>
            前往发起采集
          </Button>
          <Button onClick={() => navigate('/hosts')}>管理主机</Button>
          <Button onClick={() => navigate('/log-sources')}>配置日志源与规则</Button>
        </Space>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card loading={isLoading}>
            <Statistic title="纳管主机总数" value={summary?.total_hosts ?? 0} suffix={`台（${summary?.total_groups ?? 0} 组）`} />
            <div style={{ marginTop: 12 }}>
              <Space size={6} wrap>
                <Tag color="green">正常 {summary?.healthy_hosts ?? 0}</Tag>
                <Tag color="red">异常 {summary?.abnormal_hosts ?? 0}</Tag>
                <Tag>未知 {summary?.unknown_hosts ?? 0}</Tag>
              </Space>
            </div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card loading={isLoading}>
            <Statistic title="日志源与定时巡检" value={summary?.total_sources ?? 0} suffix="个日志源" />
            <div style={{ marginTop: 12 }}>
              <Tag color="blue">启用定时巡检 {summary?.active_schedules ?? 0} 项</Tag>
            </div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card loading={isLoading}>
            <Statistic title="累计分析报告" value={summary?.total_reports ?? 0} suffix="份" />
            <div style={{ marginTop: 12 }}>
              <Tag color={(summary?.failed_tasks_7d ?? 0) > 0 ? 'orange' : 'green'}>
                近 7 天失败任务 {summary?.failed_tasks_7d ?? 0} 次
              </Tag>
            </div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card loading={isLoading}>
            <Statistic title="近 7 天告警推送" value={summary?.alerts_7d ?? 0} suffix="次" />
            <div style={{ marginTop: 12 }}>
              <Typography.Text type="secondary">主机在线健康率 {healthyRate}%</Typography.Text>
            </div>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={14}>
          <Card title="近 7 天采集与异常趋势" loading={isLoading}>
            {summary && summary.daily_trends.length > 0 ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {summary.daily_trends.map((point) => {
                  const pct = point.abnormal_count > 0 ? Math.max(4, Math.round((point.abnormal_count / maxAbnormal) * 100)) : 0;
                  return (
                    <div
                      key={point.date}
                      style={{ display: 'grid', gridTemplateColumns: '100px 1fr 190px', alignItems: 'center', gap: 12 }}
                    >
                      <Typography.Text type="secondary">{point.date.slice(5)}</Typography.Text>
                      <Progress
                        percent={pct}
                        showInfo={false}
                        strokeColor={point.burst_count > 0 ? '#ff4d4f' : '#1677ff'}
                        trailColor="#f0f0f0"
                      />
                      <Space size={6}>
                        <Tag color="blue">采集 {point.task_count}</Tag>
                        <Tag color={point.abnormal_count > 0 ? 'volcano' : 'default'}>异常 {point.abnormal_count}</Tag>
                        {point.burst_count > 0 && <Tag color="red">突增 {point.burst_count}</Tag>}
                      </Space>
                    </div>
                  );
                })}
              </div>
            ) : (
              <Empty description="暂无趋势数据" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="主机健康度分布" loading={isLoading}>
            <Space direction="vertical" style={{ width: '100%' }} size="middle">
              <div style={{ textAlign: 'center', padding: '8px 0' }}>
                <Progress
                  type="dashboard"
                  percent={healthyRate}
                  strokeColor={healthyRate >= 80 ? '#52c41a' : healthyRate >= 50 ? '#faad14' : '#ff4d4f'}
                  format={(pct) => `${pct ?? 0}% 正常`}
                />
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-around' }}>
                <Statistic title="正常主机" value={summary?.healthy_hosts ?? 0} valueStyle={{ color: '#52c41a', fontSize: 20 }} />
                <Statistic title="故障/认证异常" value={summary?.abnormal_hosts ?? 0} valueStyle={{ color: '#ff4d4f', fontSize: 20 }} />
                <Statistic title="未检测" value={summary?.unknown_hosts ?? 0} valueStyle={{ fontSize: 20 }} />
              </div>
            </Space>
          </Card>
        </Col>
      </Row>

      <Card title="高频异常模式 Top 榜（跨近期报告聚合）" loading={isLoading}>
        <Table
          rowKey="template"
          columns={topColumns}
          dataSource={summary?.top_patterns ?? []}
          pagination={false}
          size="small"
          locale={{ emptyText: '近期暂无异常日志模式' }}
        />
      </Card>
    </Space>
  );
}
