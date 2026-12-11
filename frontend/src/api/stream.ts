import { getToken } from './client';
import type { TaskProgressItem } from './types';

interface StreamHandlers {
  onItems: (items: TaskProgressItem[]) => void;
  onError?: (error: Error) => void;
}

export function subscribeTaskProgress(taskId: number, handlers: StreamHandlers): () => void {
  const controller = new AbortController();
  const { onItems, onError } = handlers;

  void (async () => {
    const token = getToken();
    const headers: Record<string, string> = { Accept: 'text/event-stream' };
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    try {
      const response = await fetch(`/api/collection-tasks/${taskId}/stream`, {
        headers,
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        onError?.(new Error(`进度流连接失败（${response.status}）`));
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() ?? '';
        events.forEach((event) => parseEvent(event, onItems));
      }
    } catch (error) {
      if (controller.signal.aborted) {
        return;
      }
      onError?.(error instanceof Error ? error : new Error('进度流连接异常'));
    }
  })();

  return () => controller.abort();
}

function parseEvent(event: string, onItems: (items: TaskProgressItem[]) => void): void {
  event
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .forEach((line) => {
      const payload = line.slice(5).trim();
      if (!payload) {
        return;
      }
      try {
        const parsed = JSON.parse(payload);
        if (Array.isArray(parsed)) {
          onItems(parsed as TaskProgressItem[]);
        }
      } catch {
        return;
      }
    });
}
