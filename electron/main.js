// Thin Electron shell: starts the bundled Python backend on a free local
// port, waits for it, then shows the UI it serves in a window.
const { app, BrowserWindow, dialog, shell } = require('electron')
const { spawn } = require('child_process')
const net = require('net')
const http = require('http')
const path = require('path')

let backend = null
let win = null

const resDir = app.isPackaged ? process.resourcesPath : path.join(__dirname, '..', 'build')
const backendExe = app.isPackaged
  ? path.join(resDir, 'backend', 'tally-backend.exe')
  : path.join(resDir, 'py', 'tally-backend', 'tally-backend.exe')
const staticDir = app.isPackaged ? path.join(resDir, 'static') : path.join(__dirname, '..', 'frontend', 'dist')

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer()
    srv.once('error', reject)
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address()
      srv.close(() => resolve(port))
    })
  })
}

function waitForHealth(port, tries = 60) {
  return new Promise((resolve, reject) => {
    const attempt = (n) => {
      const req = http.get({ host: '127.0.0.1', port, path: '/api/health', timeout: 1000 }, (res) => {
        res.resume()
        res.statusCode === 200 ? resolve() : retry(n)
      })
      req.on('error', () => retry(n))
      req.on('timeout', () => req.destroy())
    }
    const retry = (n) => (n <= 0 ? reject(new Error('Backend did not start')) : setTimeout(() => attempt(n - 1), 500))
    attempt(tries)
  })
}

function stopBackend() {
  if (backend && !backend.killed) {
    try {
      spawn('taskkill', ['/pid', String(backend.pid), '/T', '/F'], { windowsHide: true })
    } catch { /* already gone */ }
  }
  backend = null
}

async function start() {
  const port = await freePort()
  backend = spawn(backendExe, [], {
    windowsHide: true,
    env: {
      ...process.env,
      TALLY_CLIENT_PORT: String(port),
      TALLY_CLIENT_HOME: app.getPath('userData'),
      TALLY_CLIENT_STATIC: staticDir,
    },
  })
  backend.on('exit', (code) => {
    if (!app.isQuitting && code) dialog.showErrorBox('BM Agents', `The local service stopped (code ${code}).`)
  })
  await waitForHealth(port)

  win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1000,
    minHeight: 640,
    title: 'BM Agents',
    backgroundColor: '#0c0a08',
    autoHideMenuBar: true,
    icon: path.join(__dirname, 'icon.png'),
  })
  win.removeMenu()
  win.loadURL(`http://127.0.0.1:${port}/`)
  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url)
    return { action: 'deny' }
  })
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (win) {
      if (win.isMinimized()) win.restore()
      win.focus()
    }
  })
  app.whenReady().then(() =>
    start().catch((e) => {
      dialog.showErrorBox('BM Agents', String(e.message || e))
      app.quit()
    }),
  )
  app.on('before-quit', () => {
    app.isQuitting = true
    stopBackend()
  })
  app.on('window-all-closed', () => app.quit())
}
