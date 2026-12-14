import { spawn } from 'node:child_process';
import { createReadStream } from 'node:fs';
import { mkdtemp, readdir, rm, stat } from 'node:fs/promises';
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { connect, createServer as createTcpServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { pipeline } from 'node:stream/promises';
import { VIDEO_EGRESS_SOCKET, VIDEO_PROXY_PORT, VIDEO_RUNNER_SOCKET } from './video-download-ipc';
import { YOUTUBE_ATTEMPT_BYTES, YOUTUBE_MAX_BYTES } from './youtube-limits';

// This container has no network interface other than loopback. The job worker
// validates and opens each upstream connection through the shared Unix socket.
const proxy = createTcpServer(client => {
  const upstream = connect(VIDEO_EGRESS_SOCKET);
  client.on('error', () => upstream.destroy());
  upstream.on('error', () => client.destroy());
  client.once('close', () => upstream.destroy());
  upstream.once('close', () => client.destroy());
  client.pipe(upstream).pipe(client);
});

type Attempt = { id: string; directory: string; running: boolean; size?: number; retention?: ReturnType<typeof setTimeout> };
let attempt: Attempt | undefined;
let allocating = false;

async function cleanup(current: Attempt) {
  clearTimeout(current.retention);
  current.running = true;
  await rm(current.directory, { recursive: true, force: true });
  if (attempt === current) attempt = undefined;
}

async function run(request: IncomingMessage, response: ServerResponse, id: string) {
  let body = '';
  for await (const chunk of request) {
    body += chunk.toString();
    if (body.length > 12_288) return void response.writeHead(413).end();
  }
  const args: unknown = JSON.parse(body);
  if (!Array.isArray(args) || args.some(arg => typeof arg !== 'string')) return void response.writeHead(400).end();
  if (allocating || attempt?.running) return void response.writeHead(409).end();
  allocating = true;
  let current: Attempt;
  try {
    if (attempt) await cleanup(attempt);
    if (response.destroyed) return;
    current = { id, directory: await mkdtemp(join(tmpdir(), 'video-runner-')), running: true };
    attempt = current;
  } finally {
    allocating = false;
  }
  const child = spawn('/opt/yt/bin/yt-dlp', args, {
    cwd: current.directory, detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: { NODE_ENV: 'production', PATH: '/usr/bin:/bin', NO_PROXY: '' },
  });
  const kill = () => {
    if (!child.pid) return;
    try { process.kill(-child.pid, 'SIGKILL'); } catch { /* Process group already exited. */ }
  };
  response.writeHead(200, { 'content-type': 'application/x-ndjson' });
  response.flushHeaders();
  response.once('close', kill);
  if (response.destroyed) kill();
  let limited = false;
  let checking = false;
  const deadline = setTimeout(kill, 5 * 60_000);
  const disk = setInterval(async () => {
    if (checking || limited) return;
    checking = true;
    try {
      const files = await readdir(current.directory);
      const sizes = await Promise.all(files.map(async name =>
        (await stat(join(current.directory, name)).catch(error => {
          if (error.code !== 'ENOENT') throw error;
        }))?.size ?? 0));
      if (sizes.reduce((total, size) => total + size, 0) > YOUTUBE_ATTEMPT_BYTES) {
        limited = true;
        kill();
      }
    } catch { kill(); }
    finally { checking = false; }
  }, 500);
  const stdout = createInterface({ input: child.stdout });
  const stderr = createInterface({ input: child.stderr });
  function forward(stream: 'stdout' | 'stderr', line: string) {
    if (!response.destroyed) response.write(JSON.stringify({ stream, line: line.slice(0, 8192) }) + '\n');
  }
  stdout.on('line', line => forward('stdout', line));
  stderr.on('line', line => forward('stderr', line));
  try {
    const ok = await new Promise<boolean>((resolve, reject) => {
      child.once('error', reject);
      child.once('close', code => resolve(code === 0));
    });
    if (ok && !response.destroyed) {
      const file = await stat(join(current.directory, 'social.mp4')).catch(() => undefined);
      if (file?.isFile() && file.size && file.size <= YOUTUBE_MAX_BYTES) current.size = file.size;
      else if (file && file.size > YOUTUBE_MAX_BYTES) limited = true;
    }
    current.running = false;
    if (!current.size) await cleanup(current);
    else current.retention = setTimeout(() => { void cleanup(current).catch(() => {}); }, 30_000);
    response.end(JSON.stringify({ ok, limited }) + '\n');
  } catch {
    await cleanup(current);
    response.destroy();
  } finally {
    clearInterval(disk);
    clearTimeout(deadline);
    stdout.close();
    stderr.close();
    response.removeListener('close', kill);
  }
}

const server = createServer((request, response) => {
  void (async () => {
    if (request.method === 'GET' && request.url === '/health') return void response.writeHead(204).end();
    const path = /^\/(run|result)\/([a-f0-9]{32})$/.exec(request.url ?? '');
    if (!path) return void response.writeHead(404).end();
    const [, route, id] = path;
    if (request.method === 'POST' && route === 'run') return run(request, response, id);
    const current = attempt;
    if (request.method !== 'GET' || route !== 'result' || !current || current.id !== id ||
        current.running || !current.size) return void response.writeHead(404).end();
    current.running = true;
    clearTimeout(current.retention);
    try {
      response.writeHead(200, { 'content-type': 'video/mp4', 'content-length': current.size });
      await pipeline(createReadStream(join(current.directory, 'social.mp4')), response);
    } finally { await cleanup(current); }
  })().catch(() => response.destroy());
});

async function start() {
  await rm(VIDEO_RUNNER_SOCKET, { force: true });
  for (const name of await readdir(tmpdir())) {
    if (name.startsWith('video-runner-')) await rm(join(tmpdir(), name), { recursive: true, force: true });
  }
  proxy.listen(VIDEO_PROXY_PORT, '127.0.0.1', () => server.listen(VIDEO_RUNNER_SOCKET));
}
void start().catch(error => { console.error(error); process.exitCode = 1; });
