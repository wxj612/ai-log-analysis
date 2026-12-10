import { useMemo, useState } from 'react';
import { Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { Button, Form, Input, Layout, Menu, Modal, Space, Typography, message } from 'antd';
import { clearToken, errorMessage, getToken } from './api/client';
import { authApi } from './api/endpoints';
import { useCurrentUser } from './api/hooks';
import AuditLogs from './pages/AuditLogs';
import Channels from './pages/Channels';
import Dashboard from './pages/Dashboard';
import HostGroups from './pages/HostGroups';
import Hosts from './pages/Hosts';
import LogSources from './pages/LogSources';
import Login from './pages/Login';
import Reports from './pages/Reports';
import Schedules from './pages/Schedules';
import Settings from './pages/Settings';

const NAV_ITEMS = [
  { key: '/dashboard', label: '概览大盘' },
  { key: '/reports', label: '分析报告' },
  { key: '/host-groups', label: '主机组' },
  { key: '/hosts', label: '主机' },
  { key: '/log-sources', label: '日志源与规则' },
  { key: '/schedules', label: '定时巡检' },
  { key: '/channels', label: '通知与告警' },
  { key: '/audit-logs', label: '审计日志' },
  { key: '/settings', label: 'AI 设置' },
];

interface PasswordFormValues {
  old_password: string;
  new_password: string;
  confirm_password: string;
}

function MainLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { data: currentUser } = useCurrentUser();
  const [pwdOpen, setPwdOpen] = useState(false);
  const [pwdSubmitting, setPwdSubmitting] = useState(false);
  const [pwdForm] = Form.useForm<PasswordFormValues>();

  const selected = useMemo(() => {
    const match = NAV_ITEMS.find(
      (item) => location.pathname === item.key || location.pathname.startsWith(`${item.key}/`),
    );
    return match?.key ?? '/dashboard';
  }, [location.pathname]);

  function handleLogout() {
    clearToken();
    navigate('/login', { replace: true });
  }

  async function handleChangePassword() {
    try {
      const values = await pwdForm.validateFields();
      if (values.new_password !== values.confirm_password) {
        message.error('两次输入的新密码不一致');
        return;
      }
      setPwdSubmitting(true);
      await authApi.changePassword(values.old_password, values.new_password);
      message.success('密码修改成功');
      setPwdOpen(false);
      pwdForm.resetFields();
    } catch (error) {
      if (error instanceof Error) {
        message.error(errorMessage(error));
      }
    } finally {
      setPwdSubmitting(false);
    }
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Sider theme="light" width={208}>
        <div
          style={{
            height: 56,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontWeight: 600,
            gap: 8,
          }}
        >
          <img src="/logo.png" alt="logo" style={{ width: 32, height: 32 }} />
          AI 日志分析
        </div>
        <Menu
          mode="inline"
          selectedKeys={[selected]}
          items={NAV_ITEMS}
          onClick={({ key }) => navigate(key)}
        />
      </Layout.Sider>
      <Layout>
        <Layout.Header
          style={{
            background: '#fff',
            padding: '0 24px',
            display: 'flex',
            justifyContent: 'flex-end',
            alignItems: 'center',
          }}
        >
          <Space size="middle">
            {currentUser && <Typography.Text type="secondary">当前用户：{currentUser.username}</Typography.Text>}
            <Button
              type="link"
              size="small"
              onClick={() => {
                pwdForm.resetFields();
                setPwdOpen(true);
              }}
            >
              修改密码
            </Button>
            <Button type="link" size="small" onClick={handleLogout}>
              退出登录
            </Button>
          </Space>
        </Layout.Header>
        <Layout.Content style={{ padding: 24 }}>
          <Outlet />
        </Layout.Content>
      </Layout>

      <Modal
        title="修改登录密码"
        open={pwdOpen}
        onOk={handleChangePassword}
        confirmLoading={pwdSubmitting}
        onCancel={() => setPwdOpen(false)}
      >
        <Form form={pwdForm} layout="vertical">
          <Form.Item
            name="old_password"
            label="当前密码"
            rules={[{ required: true, message: '请输入当前密码' }]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="new_password"
            label="新密码（至少 6 位）"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 6, message: '新密码长度不能少于 6 位' },
            ]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="confirm_password"
            label="确认新密码"
            rules={[{ required: true, message: '请再次输入新密码' }]}
          >
            <Input.Password />
          </Form.Item>
        </Form>
      </Modal>
    </Layout>
  );
}

function RequireAuth() {
  if (!getToken()) {
    return <Navigate to="/login" replace />;
  }
  return <MainLayout />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth />}>
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/reports/:id" element={<Reports />} />
        <Route path="/host-groups" element={<HostGroups />} />
        <Route path="/hosts" element={<Hosts />} />
        <Route path="/log-sources" element={<LogSources />} />
        <Route path="/schedules" element={<Schedules />} />
        <Route path="/channels" element={<Channels />} />
        <Route path="/audit-logs" element={<AuditLogs />} />
        <Route path="/settings" element={<Settings />} />
      </Route>
    </Routes>
  );
}
