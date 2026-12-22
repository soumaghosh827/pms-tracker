const { app, BrowserWindow, ipcMain, dialog, shell, nativeTheme } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn, execFile } = require('child_process');

nativeTheme.themeSource = 'dark';

const BACKEND = app.isPackaged
  ? path.join(process.resourcesPath, 'backend')
  : path.join(__dirname, 'backend');
const BRIDGE = path.join(BACKEND, 'bridge.py');
const WORK_ROOT = path.join(os.tmpdir(), `pms-extractor-${process.pid}`);

let win = null;
const jobs = new Map(); // id -> { dir, child, xlsx }
let pythonPromise = null;

/* ---------- Python discovery ---------- */

function pyEnv(extra = {}) {
  return { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1', ...extra };
}

function exec(cmd, args, timeout = 20000) {
  return new Promise((resolve) => {
    execFile(cmd, args, { timeout, windowsHide: true, env: pyEnv() }, (err, stdout, stderr) => {
      resolve({ ok: !err, stdout: String(stdout || ''), stderr: String(stderr || '') });
    });
  });
}

function findPython(recheck = false) {
  if (recheck) pythonPromise = null;
  if (!pythonPromise) {
    pythonPromise = (async () => {
      const candidates = [];
      if (process.env.PYTHON) candidates.push({ cmd: process.env.PYTHON, args: [] });
      if (process.platform === 'win32') {
        candidates.push({ cmd: 'python', args: [] }, { cmd: 'py', args: ['-3'] }, { cmd: 'python3', args: [] });
      } else {
        candidates.push({ cmd: 'python3', args: [] }, { cmd: 'python', args: [] });
      }
      for (const c of candidates) {
        const r = await exec(c.cmd, [...c.args, '--version']);
        if (r.ok) return { ...c, version: (r.stdout || r.stderr).trim() };
      }
      return null;
    })();
  }
  return pythonPromise;
}

ipcMain.handle('env:check', async (_e, recheck) => {
  const py = await findPython(recheck);
  if (!py) return { ok: false, reason: 'python-missing' };
  const r = await exec(py.cmd, [...py.args, '-c', 'import pdfplumber, pandas, openpyxl']);
  if (!r.ok) {
    return {
      ok: false,
      reason: 'packages-missing',
      python: py.version,
      install: `${[py.cmd, ...py.args].join(' ')} -m pip install -r backend/requirements.txt`,
    };
  }
  return { ok: true, python: py.version };
});

/* ---------- Files ---------- */

ipcMain.handle('files:pick', async () => {
  const r = await dialog.showOpenDialog(win, {
    title: 'Add PDFs',
    properties: ['openFile', 'multiSelections'],
    filters: [{ name: 'PDF', extensions: ['pdf'] }],
  });
  return r.canceled ? [] : r.filePaths;
});

/* ---------- Extraction ---------- */

ipcMain.handle('extract:run', async (_e, { id, filePath, password }) => {
  const py = await findPython();
  if (!py) return { ok: false, code: 'python-missing', message: 'Python 3 was not found on this computer.' };

  const dir = path.join(WORK_ROOT, String(id));
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });

  return new Promise((resolve) => {
    const child = spawn(py.cmd, [...py.args, BRIDGE, filePath, dir], {
      env: pyEnv({ PDF_PASSWORD: password || '' }),
      windowsHide: true,
    });
    const job = { dir, child, xlsx: null };
    jobs.set(id, job);

    let stderr = '';
    child.stderr.on('data', (d) => { stderr += d; });
    child.on('error', (err) => resolve({ ok: false, code: 'spawn', message: err.message }));
    child.on('close', (code, signal) => {
      job.child = null;
      if (signal) return resolve({ ok: false, code: 'cancelled', message: 'Cancelled' });
      const resFile = path.join(dir, 'result.json');
      if (!fs.existsSync(resFile)) {
        return resolve({
          ok: false,
          code: 'crash',
          message: 'The extractor stopped unexpectedly.',
          log: stderr.slice(-4000),
        });
      }
      try {
        const res = JSON.parse(fs.readFileSync(resFile, 'utf8'));
        if (res.ok) job.xlsx = res.xlsx;
        resolve(res);
      } catch (err) {
        resolve({ ok: false, code: 'crash', message: 'Could not read the extractor result.', log: String(err) });
      }
    });
  });
});

ipcMain.handle('extract:cancel', (_e, id) => {
  const job = jobs.get(id);
  if (job && job.child) job.child.kill();
});

function discard(id) {
  const job = jobs.get(id);
  if (!job) return;
  if (job.child) job.child.kill();
  try { fs.rmSync(job.dir, { recursive: true, force: true }); } catch { /* still locked, cleaned on quit */ }
  jobs.delete(id);
}
ipcMain.handle('job:discard', (_e, id) => discard(id));

/* ---------- Export ---------- */

ipcMain.handle('export:save', async (_e, { id, suggestedName }) => {
  const job = jobs.get(id);
  if (!job || !job.xlsx || !fs.existsSync(job.xlsx)) return { saved: false, error: 'Nothing to export yet.' };
  const r = await dialog.showSaveDialog(win, {
    title: 'Download Excel',
    defaultPath: path.join(app.getPath('downloads'), suggestedName || 'transactions.xlsx'),
    filters: [{ name: 'Excel workbook', extensions: ['xlsx'] }],
  });
  if (r.canceled || !r.filePath) return { saved: false };
  try {
    fs.copyFileSync(job.xlsx, r.filePath);
  } catch (err) {
    return { saved: false, error: `Could not save the file: ${err.message}` };
  }
  return { saved: true, path: r.filePath };
});

ipcMain.handle('shell:reveal', (_e, p) => { if (p) shell.showItemInFolder(p); });

/* ---------- Window ---------- */

function createWindow() {
  win = new BrowserWindow({
    width: 1320,
    height: 840,
    minWidth: 980,
    minHeight: 600,
    backgroundColor: '#0b0c0e',
    title: 'PMS Extractor',
    autoHideMenuBar: true,
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    trafficLightPosition: { x: 18, y: 16 },
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  // Dropping a file on the window must never navigate away from the app.
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));

  win.loadFile(path.join(__dirname, 'src', 'index.html'));
  if (process.env.DEVTOOLS) win.webContents.openDevTools({ mode: 'detach' });
  win.on('closed', () => { win = null; });
}

app.whenReady().then(() => {
  fs.mkdirSync(WORK_ROOT, { recursive: true });
  createWindow();
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('window-all-closed', () => app.quit());

app.on('before-quit', () => {
  for (const id of [...jobs.keys()]) discard(id);
  try { fs.rmSync(WORK_ROOT, { recursive: true, force: true }); } catch { /* ignore */ }
});
