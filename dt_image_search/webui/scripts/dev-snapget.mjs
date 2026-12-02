// Publish Vite's actual address so installed SnapGet dev windows can find it.
// Author: Codex (GPT-5); Created: 2026-12-02
import { mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const dataRoot = process.platform === 'darwin'
  ? join(homedir(), 'Library', 'Application Support')
  : process.platform === 'win32'
    ? process.env.LOCALAPPDATA
    : process.env.XDG_DATA_HOME || join(homedir(), '.local', 'share')
const addressFile = join(dataRoot, 'net.boldman', 'imagesearch-dev', 'SnapGet-dev', 'webui-dev.json')
const server = await createServer({
  root: fileURLToPath(new URL('..', import.meta.url)),
  server: { host: '127.0.0.1', port: 8100, strictPort: false },
})
let registration

async function stop() {
  try {
    if (registration && await readFile(addressFile, 'utf8') === registration) {
      await rm(addressFile)
    }
  } catch (error) {
    if (error.code !== 'ENOENT') console.error(error)
  } finally {
    await server.close()
  }
}

try {
  await server.listen()
  const { port } = server.httpServer.address()
  registration = JSON.stringify({ url: `http://127.0.0.1:${port}`, pid: process.pid })
  await mkdir(dirname(addressFile), { recursive: true })
  const temporaryFile = `${addressFile}.${process.pid}.tmp`
  await writeFile(temporaryFile, registration)
  await rename(temporaryFile, addressFile)
  server.printUrls()
  console.log(`SnapGet dev UI: http://127.0.0.1:${port}/snapget.html`)
} catch (error) {
  await stop()
  throw error
}

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.once(signal, async () => {
    await stop()
    process.exit(0)
  })
}
