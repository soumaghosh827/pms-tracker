const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('api', {
  platform: process.platform,
  checkEnv: (recheck) => ipcRenderer.invoke('env:check', !!recheck),
  pickFiles: () => ipcRenderer.invoke('files:pick'),
  pathForFile: (file) => webUtils.getPathForFile(file),
  extract: (args) => ipcRenderer.invoke('extract:run', args),
  cancel: (id) => ipcRenderer.invoke('extract:cancel', id),
  discard: (id) => ipcRenderer.invoke('job:discard', id),
  save: (args) => ipcRenderer.invoke('export:save', args),
  reveal: (p) => ipcRenderer.invoke('shell:reveal', p),
});
