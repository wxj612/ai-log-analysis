import { useEffect, useState } from 'react';
import { Button, Card, Form, Input, InputNumber, Space, Tag, Typography, message } from 'antd';
import { useLlmSettings, useLlmSettingsMutations } from '../api/hooks';
import { errorMessage } from '../api/client';
import type { LlmSettingsUpdate } from '../api/types';

interface SettingsFormValues {
  base_url: string;
  model: string;
  timeout_seconds: number;
  api_key?: string;
}

export default function Settings() {
  const { data: settings, isLoading } = useLlmSettings();
  const { update, test } = useLlmSettingsMutations();
  const [submitting, setSubmitting] = useState(false);
  const [testing, setTesting] = useState(false);
  const [form] = Form.useForm<SettingsFormValues>();

  useEffect(() => {
    if (settings) {
      form.setFieldsValue({
        base_url: settings.base_url,
        model: settings.model,
        timeout_seconds: settings.timeout_seconds,
        api_key: '',
      });
    }
  }, [settings, form]);

  async function handleSave() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      const payload: LlmSettingsUpdate = {
        base_url: values.base_url,
        model: values.model,
        timeout_seconds: values.timeout_seconds,
        api_key: values.api_key || '',
      };
      await update.mutateAsync(payload);
      form.setFieldsValue({ api_key: '' });
      message.success('AI 模型设置已保存');
    } catch (error) {
      if (error instanceof Error) {
        message.error(errorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTest() {
    try {
      setTesting(true);
      const result = await test.mutateAsync();
      if (result.ok) {
        message.success(result.message);
      } else {
        message.error(result.message);
      }
    } catch (error) {
      message.error(errorMessage(error));
    } finally {
      setTesting(false);
    }
  }

  return (
    <Card title="AI 模型设置" loading={isLoading} style={{ maxWidth: 640 }}>
      <Space direction="vertical" style={{ width: '100%' }} size="middle">
        {settings && (
          <Typography.Text type="secondary">
            当前配置来源：
            {settings.configured_in === 'db' ? <Tag color="blue">网页设置</Tag> : <Tag>环境变量（.env）</Tag>}
            {settings.api_key_configured
              ? `API Key 已配置 ${settings.api_key_preview}`
              : 'API Key 未配置'}
          </Typography.Text>
        )}
        <Form form={form} layout="vertical">
          <Form.Item
            name="base_url"
            label="API 地址"
            rules={[{ required: true, message: '请输入 API 地址' }]}
          >
            <Input placeholder="https://api.openai.com/v1" />
          </Form.Item>
          <Form.Item
            name="model"
            label="模型"
            rules={[{ required: true, message: '请输入模型' }]}
          >
            <Input placeholder="gpt-4o-mini" />
          </Form.Item>
          <Form.Item name="api_key" label="API Key">
            <Input.Password placeholder="已配置时留空则不修改" />
          </Form.Item>
          <Form.Item
            name="timeout_seconds"
            label="超时（秒）"
            rules={[{ required: true, message: '请输入超时时间' }]}
          >
            <InputNumber min={5} max={300} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" loading={submitting} onClick={handleSave}>
                保存
              </Button>
              <Button loading={testing} onClick={handleTest}>
                测试连接
              </Button>
            </Space>
          </Form.Item>
        </Form>
      </Space>
    </Card>
  );
}
