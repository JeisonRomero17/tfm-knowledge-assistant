import { act } from 'react';
import { createRoot } from 'react-dom/client';
import App from '@app';

export async function montar(container: HTMLElement, dom: any, question: string) {
  const root = createRoot(container);
  await act(async () => { root.render(<App />); });
  const textarea = dom.window.document.querySelector('textarea');
  const setter = Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')!.set!;
  await act(async () => {
    setter.call(textarea, question);
    textarea.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  });
  const form = dom.window.document.querySelector('form.chat-form');
  await act(async () => {
    form.dispatchEvent(new dom.window.Event('submit', { bubbles: true, cancelable: true }));
    await new Promise((resolve) => setTimeout(resolve, 50));
  });
}
