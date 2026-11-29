#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const { spawn, execFile } = require('child_process');

function loadEnvFile(envPath) {
  if (!fs.existsSync(envPath)) return;
  const lines = fs.readFileSync(envPath, 'utf8').split(/\r?\n/);
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eqIdx = trimmed.indexOf('=');
    if (eqIdx === -1) continue;
    const key = trimmed.slice(0, eqIdx).trim();
    let val = trimmed.slice(eqIdx + 1).trim();
    if (
      (val.startsWith('"') && val.endsWith('"')) ||
      (val.startsWith("'") && val.endsWith("'"))
    ) {
      val = val.slice(1, -1);
    }
    if (!(key in process.env)) {
      process.env[key] = val;
    }
  }
}

loadEnvFile(path.join(__dirname, '.env'));
loadEnvFile(path.resolve(__dirname, '..', '.env'));

const BOT_TOKEN = (process.env.TELEGRAM_BOT_TOKEN || '').trim();
const ALLOWED_USER_ID = Number(process.env.ALLOWED_USER_ID || 0);
const AGY_BIN = process.env.AGY_BIN || '/usr/local/bin/agy';
const BOTSKYTRAX_DIR = process.env.BOTSKYTRAX_DIR || path.resolve(__dirname, '..');
const PYTHON_BIN = process.env.PYTHON_BIN || 'python3';
const STATE_PATH = path.join(__dirname, 'state.json');

if (!BOT_TOKEN || !ALLOWED_USER_ID) {
  console.error('[FATAL] TELEGRAM_BOT_TOKEN dan ALLOWED_USER_ID wajib diisi di .env');
  process.exit(1);
}

const TG_API = `https://api.telegram.org/bot${BOT_TOKEN}`;

function loadState() {
  try {
    if (fs.existsSync(STATE_PATH)) {
      const parsed = JSON.parse(fs.readFileSync(STATE_PATH, 'utf8'));
      return {
        hasAgySession: Boolean(parsed.hasAgySession),
        targetNama: String(parsed.targetNama || 'Booster 1').trim() || 'Booster 1',
      };
    }
  } catch (err) {
    console.warn('[State] Gagal baca state.json:', err.message);
  }
  return { hasAgySession: false, targetNama: 'Booster 1' };
}

function saveState(st) {
  try {
    fs.writeFileSync(STATE_PATH, JSON.stringify(st, null, 2), 'utf8');
  } catch (err) {
    console.warn('[State] Gagal simpan state.json:', err.message);
  }
}

const state = loadState();
let activeJob = null; // { kind: 'vote'|'trax'|'agy', child, startedAt, label, cancelled }
let updateOffset = 0;

function stripAnsi(str) {
  return String(str || '').replace(
    // eslint-disable-next-line no-control-regex
    /\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])/g,
    ''
  );
}

function splitTelegramChunks(text, maxLen = 3900) {
  const clean = stripAnsi(text).trim() || '(Output kosong)';
  if (clean.length <= maxLen) return [clean];

  const chunks = [];
  let remaining = clean;
  while (remaining.length > maxLen) {
    let cut = remaining.lastIndexOf('\n', maxLen);
    if (cut < maxLen * 0.4) cut = maxLen;
    chunks.push(remaining.slice(0, cut));
    remaining = remaining.slice(cut).trimStart();
  }
  if (remaining) chunks.push(remaining);
  return chunks;
}

async function tgCall(method, payload) {
  const res = await fetch(`${TG_API}/${method}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!data.ok) {
    throw new Error(`Telegram ${method} error: ${data.description || JSON.stringify(data)}`);
  }
  return data.result;
}

async function sendText(chatId, text) {
  const chunks = splitTelegramChunks(text);
  let lastMsg = null;
  for (const chunk of chunks) {
    lastMsg = await tgCall('sendMessage', {
      chat_id: chatId,
      text: chunk,
      disable_web_page_preview: true,
    });
  }
  return lastMsg;
}

async function editText(chatId, messageId, text) {
  const clean = stripAnsi(text).trim() || '(Kosong)';
  const clipped = clean.length > 4000 ? clean.slice(0, 3990) + '\n...' : clean;
  try {
    await tgCall('editMessageText', {
      chat_id: chatId,
      message_id: messageId,
      text: clipped,
      disable_web_page_preview: true,
    });
  } catch (err) {
    if (!String(err.message).includes('message is not modified')) {
      console.warn('[TG editText]', err.message);
    }
  }
}

function runProxyCheck() {
  const scriptPath = path.join(BOTSKYTRAX_DIR, 'proxy_guard.py');
  return new Promise((resolve) => {
    execFile(
      PYTHON_BIN,
      [scriptPath],
      { cwd: BOTSKYTRAX_DIR, timeout: 15000, env: process.env },
      (err, stdout, stderr) => {
        const raw = (stdout || '').trim();
        try {
          const parsed = JSON.parse(raw);
          resolve({ code: err ? err.code || 1 : 0, data: parsed });
        } catch {
          resolve({
            code: err ? err.code || 1 : 1,
            data: { ok: false, error: stripAnsi(stderr || raw || (err ? err.message : 'Gagal cek IP')) },
          });
        }
      }
    );
  });
}

function spawnPythonTask({ kind, label, scriptRelPath, args, chatId }) {
  return new Promise(async (resolve) => {
    const statusMsg = await sendText(chatId, `[${label}] Memeriksa IP proxy Indonesia...`);
    const ipCheck = await runProxyCheck();

    if (!ipCheck.data.ok) {
      const reason = ipCheck.data.error || `IP terdeteksi ${ipCheck.data.ip || '?'} (${ipCheck.data.country || '?'}) - bukan ID`;
      await editText(chatId, statusMsg.message_id, `[${label}] DIBATALKAN oleh IP Guard:\n${reason}`);
      resolve();
      return;
    }

    await editText(
      chatId,
      statusMsg.message_id,
      `[${label}] IP Guard OK: ${ipCheck.data.ip} (${ipCheck.data.country} - ${ipCheck.data.city || '-'})\nSedang berjalan...`
    );

    const scriptPath = path.join(BOTSKYTRAX_DIR, scriptRelPath);
    const startedAt = Date.now();
    let stdoutBuf = '';
    let stderrBuf = '';

    const child = spawn(PYTHON_BIN, ['-u', scriptPath, ...args], {
      cwd: path.dirname(scriptPath),
      env: { ...process.env, PYTHONUNBUFFERED: '1', NO_COLOR: '1' },
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    activeJob = { kind, child, startedAt, label, cancelled: false };

    child.stdout.on('data', (chunk) => {
      stdoutBuf += chunk.toString('utf8');
      if (stdoutBuf.length > 24000) stdoutBuf = stdoutBuf.slice(-16000);
    });
    child.stderr.on('data', (chunk) => {
      stderrBuf += chunk.toString('utf8');
      if (stderrBuf.length > 8000) stderrBuf = stderrBuf.slice(-4000);
    });

    const heartbeat = setInterval(() => {
      if (!activeJob || activeJob.child !== child) return;
      const elapsed = Math.round((Date.now() - startedAt) / 1000);
      const tail = stripAnsi(stdoutBuf).trim().split('\n').slice(-6).join('\n');
      editText(
        chatId,
        statusMsg.message_id,
        `[${label}] Berjalan (${elapsed}s)...\n\n${tail || 'Menunggu output...'}`
      );
    }, 10000);

    child.on('error', async (err) => {
      clearInterval(heartbeat);
      activeJob = null;
      await sendText(chatId, `[${label}] Error menjalankan proses: ${err.message}`);
      resolve();
    });

    child.on('close', async (code) => {
      clearInterval(heartbeat);
      const wasCancelled = Boolean(activeJob && activeJob.cancelled);
      activeJob = null;
      const elapsed = Math.round((Date.now() - startedAt) / 1000);

      if (wasCancelled) {
        await editText(chatId, statusMsg.message_id, `[${label}] Dihentikan oleh pengguna (${elapsed}s).`);
        resolve();
        return;
      }

      const tail = stripAnsi(stdoutBuf).trim().split('\n').slice(-18).join('\n');
      const errTail = stripAnsi(stderrBuf).trim().split('\n').slice(-6).join('\n');
      const header = code === 0
        ? `[${label}] SELESAI (${elapsed}s)`
        : `[${label}] GAGAL (exit ${code}, ${elapsed}s)`;
      const body = [header, tail, errTail ? `STDERR:\n${errTail}` : ''].filter(Boolean).join('\n\n');
      await sendText(chatId, body);
      resolve();
    });
  });
}

function parseAgyJsonOutput(stdoutRaw, stderrRaw) {
  const cleanOut = stripAnsi(stdoutRaw).trim();
  const cleanErr = stripAnsi(stderrRaw).trim();
  if (!cleanOut) {
    return cleanErr || '(Tidak ada output dari agy)';
  }
  const lines = cleanOut.split(/\r?\n/).reverse();
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed.startsWith('{')) continue;
    try {
      const obj = JSON.parse(trimmed);
      if (typeof obj.response === 'string' && obj.response.trim()) return obj.response.trim();
      if (typeof obj.result === 'string' && obj.result.trim()) return obj.result.trim();
      if (typeof obj.message === 'string' && obj.message.trim()) return obj.message.trim();
    } catch {
      // ignore non-json line
    }
  }
  return cleanOut;
}

function runAgyPrompt(promptText, chatId) {
  return new Promise(async (resolve) => {
    const statusMsg = await sendText(chatId, '[agy] Memproses...');
    const args = ['-p', promptText, '--dangerously-skip-permissions', '--output-format', 'json'];
    if (state.hasAgySession) args.push('-c');

    const startedAt = Date.now();
    let stdoutBuf = '';
    let stderrBuf = '';

    const child = spawn(AGY_BIN, args, {
      cwd: BOTSKYTRAX_DIR,
      env: {
        ...process.env,
        HOME: '/root',
        PATH: `/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${process.env.PATH || ''}`,
        NO_COLOR: '1',
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    activeJob = { kind: 'agy', child, startedAt, label: 'agy', cancelled: false };

    child.stdout.on('data', (c) => { stdoutBuf += c.toString('utf8'); });
    child.stderr.on('data', (c) => { stderrBuf += c.toString('utf8'); });

    const heartbeat = setInterval(() => {
      if (!activeJob || activeJob.child !== child) return;
      const elapsed = Math.round((Date.now() - startedAt) / 1000);
      editText(chatId, statusMsg.message_id, `[agy] Masih bekerja (${elapsed}s)...`);
    }, 15000);

    child.on('error', async (err) => {
      clearInterval(heartbeat);
      activeJob = null;
      await editText(chatId, statusMsg.message_id, `[agy] Gagal menjalankan agy: ${err.message}`);
      resolve();
    });

    child.on('close', async (code) => {
      clearInterval(heartbeat);
      const wasCancelled = Boolean(activeJob && activeJob.cancelled);
      activeJob = null;
      const elapsed = Math.round((Date.now() - startedAt) / 1000);

      if (wasCancelled) {
        await editText(chatId, statusMsg.message_id, `[agy] Dibatalkan (${elapsed}s).`);
        resolve();
        return;
      }

      if (code === 0) {
        state.hasAgySession = true;
        saveState(state);
      }

      const reply = parseAgyJsonOutput(stdoutBuf, stderrBuf);
      await sendText(chatId, reply);
      resolve();
    });
  });
}

function getTraxProgressSummary() {
  const progPath = path.join(BOTSKYTRAX_DIR, 'trax', 'progress.json');
  const emailPath = path.join(BOTSKYTRAX_DIR, 'trax', 'email.json');
  try {
    const prog = fs.existsSync(progPath) ? JSON.parse(fs.readFileSync(progPath, 'utf8')) : {};
    let totalEmails = 0;
    if (fs.existsSync(emailPath)) {
      const emails = JSON.parse(fs.readFileSync(emailPath, 'utf8'));
      totalEmails = Array.isArray(emails) ? emails.length : 0;
    }
    return `Skytrax Progress: ${prog.next_index || 0}/${totalEmails} email | Total terkirim: ${prog.total_votes_sent || 0} votes`;
  } catch (err) {
    return `Skytrax Progress: gagal baca (${err.message})`;
  }
}

async function handleMessage(msg) {
  if (!msg || !msg.from || !msg.chat) return;
  if (msg.from.id !== ALLOWED_USER_ID) return;

  const chatId = msg.chat.id;
  const text = (msg.text || '').trim();
  if (!text) return;

  if (!text.startsWith('/')) {
    if (activeJob) {
      await sendText(chatId, `Masih ada proses berjalan: ${activeJob.label}. Gunakan /stop jika ingin membatalkan.`);
      return;
    }
    await runAgyPrompt(text, chatId);
    return;
  }

  const parts = text.split(/\s+/);
  const cmd = parts[0].split('@')[0].toLowerCase();
  const arg = parts[1] || '';
  const argRest = parts.slice(1).join(' ').trim();

  if (cmd === '/start' || cmd === '/help') {
    await sendText(
      chatId,
      [
        'sky7asli — SkyVote & Skytrax Bot',
        '',
        'Command khusus SkyVote & Skytrax:',
        '/cekip — Cek IP & negara proxy aktif (wajib ID)',
        `/target [nama] — Lihat/ganti target SkyVote (aktif: ${state.targetNama})`,
        '/vote [10|100|1000] — Jalankan SkyVote (auto-pindah Booster jika penuh)',
        '/trax [10|100|1000] — Jalankan Skytrax (default 10)',
        '/status — Cek proses aktif, target, & progress Skytrax',
        '/stop — Hentikan proses yang sedang berjalan',
        '',
        'Chat biasa (tanpa "/") langsung diteruskan ke agy.',
      ].join('\n')
    );
    return;
  }

  if (cmd === '/target') {
    if (!argRest) {
      await sendText(
        chatId,
        `Target SkyVote saat ini: ${state.targetNama}\n(Auto-pindah Booster 1..10 aktif jika kuota harian penuh)\n\nGanti dengan: /target Booster 2`
      );
      return;
    }
    state.targetNama = argRest;
    saveState(state);
    await sendText(chatId, `Target SkyVote diubah ke: ${state.targetNama}`);
    return;
  }

  if (cmd === '/cekip') {
    const res = await runProxyCheck();
    const d = res.data;
    if (d.error) {
      await sendText(chatId, `[IP GUARD] GAGAL:\n${d.error}`);
    } else {
      await sendText(
        chatId,
        [
          `[IP GUARD] ${d.ok ? 'AMAN (ID)' : 'DIBLOKIR (Bukan ID)'}`,
          `IP      : ${d.ip || '-'}`,
          `Negara  : ${d.country || '-'}`,
          `Kota    : ${d.city || '-'}`,
          `ISP/Org : ${d.org || '-'}`,
          `Proxy   : ${d.proxy_configured ? 'Aktif' : 'Belum diset'}`,
        ].join('\n')
      );
    }
    return;
  }

  if (cmd === '/status') {
    const jobText = activeJob
      ? `Aktif: ${activeJob.label} (${Math.round((Date.now() - activeJob.startedAt) / 1000)}s)`
      : 'Tidak ada proses berjalan.';
    await sendText(chatId, `${jobText}\nTarget SkyVote: ${state.targetNama}\n${getTraxProgressSummary()}`);
    return;
  }

  if (cmd === '/stop') {
    if (!activeJob || !activeJob.child) {
      await sendText(chatId, 'Tidak ada proses yang sedang berjalan.');
      return;
    }
    activeJob.cancelled = true;
    activeJob.child.kill('SIGTERM');
    await sendText(chatId, `Menghentikan ${activeJob.label}...`);
    return;
  }

  if (cmd === '/vote') {
    if (activeJob) {
      await sendText(chatId, `Masih ada proses berjalan: ${activeJob.label}. Gunakan /stop terlebih dahulu.`);
      return;
    }
    const count = arg ? Number(arg) : 10;
    if (![10, 100, 1000].includes(count)) {
      await sendText(chatId, 'Gunakan: /vote 10, /vote 100, atau /vote 1000');
      return;
    }
    await spawnPythonTask({
      kind: 'vote',
      label: `SkyVote ${count}x (${state.targetNama})`,
      scriptRelPath: path.join('vote', 'submit_vote.py'),
      args: ['--count', String(count), '--target', state.targetNama, '--yes'],
      chatId,
    });
    return;
  }

  if (cmd === '/trax') {
    if (activeJob) {
      await sendText(chatId, `Masih ada proses berjalan: ${activeJob.label}. Gunakan /stop terlebih dahulu.`);
      return;
    }
    const mode = arg ? Number(arg) : 10;
    if (![10, 100, 1000].includes(mode)) {
      await sendText(chatId, 'Gunakan: /trax 10, /trax 100, atau /trax 1000');
      return;
    }
    await spawnPythonTask({
      kind: 'trax',
      label: `Skytrax ${mode}x`,
      scriptRelPath: path.join('trax', 'submit_survey.py'),
      args: ['--mode', String(mode), '--yes'],
      chatId,
    });
    return;
  }

  await sendText(chatId, 'Command tidak dikenal. Ketik /help untuk daftar command SkyVote & Skytrax.');
}

async function pollLoop() {
  console.log(`[sky7asli] Bot aktif. Dir: ${BOTSKYTRAX_DIR}`);
  while (true) {
    try {
      const updates = await tgCall('getUpdates', {
        offset: updateOffset,
        timeout: 25,
        allowed_updates: ['message'],
      });
      for (const upd of updates) {
        updateOffset = upd.update_id + 1;
        if (upd.message) {
          await handleMessage(upd.message);
        }
      }
    } catch (err) {
      console.error('[Polling error]', err.message);
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
}

pollLoop();
