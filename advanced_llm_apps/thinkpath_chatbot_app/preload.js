const { contextBridge, ipcRenderer } = require('electron');

// The only main-process handlers the page may reach. Anything else is refused
// here, so script running in the page cannot call other IPC channels.
const ALLOWED_CHANNELS = Object.freeze([
  'window-minimize',
  'window-maximize',
  'window-close',
  'send-to-llm',
  'generate-thinking-paths',
  'generate-updated-paths',
  'execute-thinking-path'
]);

contextBridge.exposeInMainWorld('thinkpathApi', {
  invoke(channel, payload) {
    if (typeof channel !== 'string' || !ALLOWED_CHANNELS.includes(channel)) {
      return Promise.reject(new Error(`Blocked IPC channel: ${typeof channel === 'string' ? channel : typeof channel}`));
    }
    return ipcRenderer.invoke(channel, payload);
  }
});
