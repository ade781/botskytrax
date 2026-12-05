#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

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
const SUPABASE_URL = 'https://jslxlhxpwecrxjprhisx.supabase.co';
const SUPABASE_ANON_KEY =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.' +
  'eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImpzbHhsaHhwd2VjcnhqcHJoaXN4Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODY1ODY1MzIsImV4cCI6MjEwMjE2MjUzMn0.' +
  'UDL98uwq_ltqP2NaXqUYrjL16ZC60J5aZ9ko5t4pu1U';
const BOOSTER_OPTIONS = ['Booster 1', 'Booster 2', 'Booster 3', 'Booster 4', 'Booster 5'];
const STAKEHOLDER_LIMIT = 1000;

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
let activeJob = null; // { kind: 'vote'|'agy', child, startedAt, label, cancelled }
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

async function sendText(chatId, text, extra = {}) {
  const chunks = splitTelegramChunks(text);
  let lastMsg = null;
  for (let i = 0; i < chunks.length; i++) {
    const isLast = i === chunks.length - 1;
    lastMsg = await tgCall('sendMessage', {
      chat_id: chatId,
      text: chunks[i],
      disable_web_page_preview: true,
      ...(isLast ? extra : {}),
    });
  }
  return lastMsg;
}

function getTodayWib() {
  const now = new Date(Date.now() + 7 * 60 * 60 * 1000);
  return now.toISOString().slice(0, 10);
}

async function fetchBoosterStatuses() {
  const headers = {
    apikey: SUPABASE_ANON_KEY,
    Authorization: `Bearer ${SUPABASE_ANON_KEY}`,
    'Content-Type': 'application/json',
  };
  let surveyId = 20;
  let surveyName = 'Survei Aktif';
  try {
    const srvRes = await fetch(
      `${SUPABASE_URL}/rest/v1/surveys?select=id,nama,is_default&status=eq.Aktif&tipe=eq.Eksternal`,
      { headers }
    );
    if (srvRes.ok) {
      const list = await srvRes.json();
      if (Array.isArray(list) && list.length > 0) {
        const chosen = list.find((s) => s.is_default) || list[0];
        surveyId = chosen.id;
        surveyName = chosen.nama || surveyName;
      }
    }
  } catch (err) {
    console.warn('[Supabase survey]', err.message);
  }

  const tanggal = getTodayWib();
  const counts = await Promise.all(
    BOOSTER_OPTIONS.map(async (nama) => {
      try {
        const res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/employee_submission_count`, {
          method: 'POST',
          headers,
          body: JSON.stringify({ p_survey_id: surveyId, p_nama: nama, p_tanggal: tanggal }),
        });
        if (!res.ok) return { nama, count: null };
        const val = await res.json();
        return { nama, count: Number(val) || 0 };
      } catch {
        return { nama, count: null };
      }
    })
  );

  return { surveyId, surveyName, tanggal, counts };
}

function buildTargetMenuPayload(statusData) {
  const lines = [
    `Target aktif: ${state.targetNama}`,
    `Survei: ${statusData.surveyName} (${statusData.tanggal})`,
    '',
    'Kuota Booster 1–5 hari ini:',
    ...statusData.counts.map((item) => {
      const mark = item.nama === state.targetNama ? '✅ ' : '• ';
      const cnt = item.count === null ? '?' : `${item.count}/${STAKEHOLDER_LIMIT}`;
      return `${mark}${item.nama}: ${cnt}`;
    }),
    '',
    'Pilih target di bawah:',
  ];

  const rows = [];
  for (let i = 0; i < statusData.counts.length; i += 2) {
    const slice = statusData.counts.slice(i, i + 2);
    rows.push(
      slice.map((item) => {
        const prefix = item.nama === state.targetNama ? '✅ ' : '';
        const cnt = item.count === null ? '?' : item.count;
        return {
          text: `${prefix}${item.nama} (${cnt})`,
          callback_data: `set_target:${item.nama}`,
        };
      })
    );
  }

  return {
    text: lines.join('\n'),
    reply_markup: { inline_keyboard: rows },
  };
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

function spawnPythonTask({ kind, label, scriptRelPath, args, chatId }) {
  return new Promise(async (resolve) => {
    const statusMsg = await sendText(chatId, `[${label}] Memulai...`);
    const scriptPath = path.join(BOTSKYTRAX_DIR, scriptRelPath);
    const startedAt = Date.now();
    let stdoutBuf = '';
    let stderrBuf = '';
    let liveProg = '';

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
      let txt = chunk.toString('utf8');
      const progMatches = [...txt.matchAll(/__TG_PROG__:(\d+\/\d+)/g)];
      if (progMatches.length > 0) {
        liveProg = progMatches[progMatches.length - 1][1];
        txt = txt.replace(/__TG_PROG__:\d+\/\d+\r?\n?/g, '');
      }
      if (txt) {
        stderrBuf += txt;
        if (stderrBuf.length > 8000) stderrBuf = stderrBuf.slice(-4000);
      }
    });

    const heartbeat = setInterval(() => {
      if (!activeJob || activeJob.child !== child) return;
      const elapsed = Math.round((Date.now() - startedAt) / 1000);
      const tail = stripAnsi(stdoutBuf).trim().split('\n').slice(kind === 'trax' ? -12 : -6).join('\n');
      const progLine = kind === 'trax' && liveProg ? `\nTerkirim: ${liveProg}` : '';
      editText(
        chatId,
        statusMsg.message_id,
        `[${label}] Berjalan (${elapsed}s)...${progLine}\n\n${tail || 'Menunggu output...'}`
      );
    }, 2500);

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

      const cleanOut = stripAnsi(stdoutBuf).trim();
      const tail = kind === 'trax'
        ? (cleanOut.length > 3600 ? cleanOut.slice(-3600) : cleanOut)
        : cleanOut.split('\n').slice(-18).join('\n');
      const errTail = stripAnsi(stderrBuf).trim().split('\n').slice(-6).join('\n');
      const header = code === 0
        ? `[${label}] SELESAI (${elapsed}s)`
        : `[${label}] GAGAL (exit ${code}, ${elapsed}s)`;
      const body = [header, tail, errTail ? `STDERR:\n${errTail}` : ''].filter(Boolean).join('\n\n');
      if (kind === 'trax') {
        await editText(chatId, statusMsg.message_id, body);
      } else {
        await sendText(chatId, body);
      }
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
        HOME: process.env.HOME || '/home/ubuntu',
        PATH: `${process.env.HOME || '/home/ubuntu'}/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${process.env.PATH || ''}`,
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

function readTraxStats() {
  const progressPath = path.join(BOTSKYTRAX_DIR, 'trax', 'progress.json');
  const emailPath = path.join(BOTSKYTRAX_DIR, 'trax', 'email.json');
  let nextIndex = 0;
  let totalVotes = 0;
  let totalEmails = 0;
  try {
    if (fs.existsSync(progressPath)) {
      const p = JSON.parse(fs.readFileSync(progressPath, 'utf8'));
      nextIndex = Number(p.next_index || 0);
      totalVotes = Number(p.total_votes_sent || 0);
    }
  } catch { }
  try {
    if (fs.existsSync(emailPath)) {
      const e = JSON.parse(fs.readFileSync(emailPath, 'utf8'));
      if (Array.isArray(e)) totalEmails = e.length;
    }
  } catch { }
  const remaining = Math.max(0, totalEmails - nextIndex);
  return { totalVotes, nextIndex, totalEmails, remaining };
}

function buildVoteMenuMarkup() {
  return {
    inline_keyboard: [
      [{ text: '🚀 10x Vote', callback_data: 'run_vote:10' }],
      [{ text: '⚡ 100x Vote', callback_data: 'run_vote:100' }],
      [{ text: '🔥 1000x Vote', callback_data: 'run_vote:1000' }],
      [{ text: `🎯 Ganti Target (${state.targetNama})`, callback_data: 'menu:target' }],
    ],
  };
}

function buildTraxMenuMarkup() {
  return {
    inline_keyboard: [
      [{ text: '🚀 10x Trax (1 email)', callback_data: 'run_trax:10' }],
      [{ text: '⚡ 100x Trax (10 email)', callback_data: 'run_trax:100' }],
      [{ text: '🔥 1000x Trax (100 email)', callback_data: 'run_trax:1000' }],
    ],
  };
}

async function registerBotCommands() {
  try {
    await tgCall('setMyCommands', {
      commands: [
        { command: 'start', description: 'Buka menu utama SkyVote & Skytrax' },
        { command: 'vote', description: 'Jalankan SkyVote (10 / 100 / 1000)' },
        { command: 'trax', description: 'Jalankan Skytrax (10 / 100 / 1000)' },
        { command: 'target', description: 'Cek kuota & pilih Booster 1-5' },
        { command: 'status', description: 'Cek proses aktif, target & sisa email' },
        { command: 'stop', description: 'Hentikan proses yang berjalan' },
        { command: 'help', description: 'Tampilkan bantuan & menu' },
      ],
    });
  } catch (err) {
    console.warn('[setMyCommands]', err.message);
  }
}

async function handleMessage(msg) {
  if (!msg || !msg.from || !msg.chat) return;
  if (msg.from.id !== ALLOWED_USER_ID) {
    console.warn(`[IGNORED] Pesan dari user_id=${msg.from.id} (bukan ${ALLOWED_USER_ID})`);
    return;
  }

  const chatId = msg.chat.id;
  const text = (msg.text || '').trim();
  console.log(`[MSG] from=${msg.from.id} text=${JSON.stringify(text)}`);
  if (!text) return;

  if (!text.startsWith('/')) {
    if (activeJob) {
      await sendText(chatId, `Masih ada proses berjalan: ${activeJob.label}. Gunakan /stop jika ingin membatalkan.`);
      return;
    }
    runAgyPrompt(text, chatId).catch((err) => console.error('[agy error]', err.message));
    return;
  }

  const parts = text.split(/\s+/);
  const cmd = parts[0].split('@')[0].toLowerCase();
  const arg = parts[1] || '';
  const argRest = parts.slice(1).join(' ').trim();

  if (cmd === '/start' || cmd === '/help') {
    const trax = readTraxStats();
    await sendText(
      chatId,
      [
        'sky7asli — SkyVote & Skytrax Bot',
        `Target SkyVote aktif: ${state.targetNama}`,
        `Skytrax: ${trax.totalVotes.toLocaleString('id-ID')} votes | Sisa email: ${trax.remaining.toLocaleString('id-ID')}/${trax.totalEmails.toLocaleString('id-ID')}`,
        '',
        'Command:',
        '/vote — Pilih & jalankan SkyVote (10 / 100 / 1000)',
        '/trax — Pilih & jalankan Skytrax (10 / 100 / 1000)',
        '/target — Cek kuota & pilih Booster 1–5',
        '/status — Cek proses aktif, target & sisa email',
        '/stop — Hentikan proses berjalan',
        '',
        'Chat biasa (tanpa "/") langsung diteruskan ke agy.',
      ].join('\n')
    );
    return;
  }

  if (cmd === '/target') {
    if (!argRest) {
      const statusData = await fetchBoosterStatuses();
      const menu = buildTargetMenuPayload(statusData);
      await sendText(chatId, menu.text, { reply_markup: menu.reply_markup });
      return;
    }
    state.targetNama = argRest;
    saveState(state);
    await sendText(chatId, `Target SkyVote diubah ke: ${state.targetNama}`);
    return;
  }

  if (cmd === '/status') {
    const trax = readTraxStats();
    const jobText = activeJob
      ? `Aktif: ${activeJob.label} (${Math.round((Date.now() - activeJob.startedAt) / 1000)}s)`
      : 'Tidak ada proses berjalan.';
    await sendText(
      chatId,
      `${jobText}\nTarget SkyVote: ${state.targetNama}\nSkytrax: ${trax.totalVotes.toLocaleString('id-ID')} votes | Sisa email: ${trax.remaining.toLocaleString('id-ID')}`
    );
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
    if (!arg) {
      await sendText(
        chatId,
        `Pilih jumlah SkyVote untuk target ${state.targetNama}:`,
        { reply_markup: buildVoteMenuMarkup() }
      );
      return;
    }
    const count = Number(arg);
    if (![10, 100, 1000].includes(count)) {
      await sendText(chatId, 'Gunakan: /vote 10, /vote 100, atau /vote 1000');
      return;
    }
    spawnPythonTask({
      kind: 'vote',
      label: `SkyVote ${count}x (${state.targetNama})`,
      scriptRelPath: path.join('vote', 'submit_vote.py'),
      args: ['--count', String(count), '--target', state.targetNama, '--yes'],
      chatId,
    }).catch((err) => console.error('[vote error]', err.message));
    return;
  }

  if (cmd === '/trax') {
    if (activeJob) {
      await sendText(chatId, `Masih ada proses berjalan: ${activeJob.label}. Gunakan /stop terlebih dahulu.`);
      return;
    }
    const trax = readTraxStats();
    if (!arg) {
      await sendText(
        chatId,
        `Pilih jumlah Skytrax Survey:\nTotal terkirim: ${trax.totalVotes.toLocaleString('id-ID')} votes\nSisa email: ${trax.remaining.toLocaleString('id-ID')}/${trax.totalEmails.toLocaleString('id-ID')}`,
        { reply_markup: buildTraxMenuMarkup() }
      );
      return;
    }
    const count = Number(arg);
    if (![10, 100, 1000].includes(count)) {
      await sendText(chatId, 'Gunakan: /trax 10, /trax 100, atau /trax 1000');
      return;
    }
    spawnPythonTask({
      kind: 'trax',
      label: `Skytrax ${count}x`,
      scriptRelPath: path.join('trax', 'submit_survey.py'),
      args: ['--mode', String(count), '--yes', '--allow-non-id', '--tg'],
      chatId,
    }).catch((err) => console.error('[trax error]', err.message));
    return;
  }

  await sendText(chatId, 'Command tidak dikenal. Ketik /help untuk daftar command.');
}

async function handleCallbackQuery(cb) {
  if (!cb || !cb.from) return;
  if (cb.from.id !== ALLOWED_USER_ID) {
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Tidak diizinkan.', show_alert: true });
    } catch { }
    return;
  }
  const data = String(cb.data || '');
  const chatId = cb.message && cb.message.chat ? cb.message.chat.id : ALLOWED_USER_ID;

  if (data.startsWith('set_target:')) {
    const newTarget = data.slice('set_target:'.length).trim();
    if (newTarget) {
      state.targetNama = newTarget;
      saveState(state);
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Target diubah ke ${newTarget}` });
      } catch { }
      if (cb.message && cb.message.chat) {
        const statusData = await fetchBoosterStatuses();
        const menu = buildTargetMenuPayload(statusData);
        try {
          await tgCall('editMessageText', {
            chat_id: chatId,
            message_id: cb.message.message_id,
            text: menu.text,
            reply_markup: menu.reply_markup,
            disable_web_page_preview: true,
          });
        } catch (err) {
          if (!String(err.message).includes('message is not modified')) {
            console.warn('[CB editMessageText]', err.message);
          }
        }
      }
    }
    return;
  }

  if (data.startsWith('run_vote:')) {
    const count = Number(data.slice('run_vote:'.length));
    if (activeJob) {
      try {
        await tgCall('answerCallbackQuery', {
          callback_query_id: cb.id,
          text: `Masih ada proses berjalan: ${activeJob.label}`,
          show_alert: true,
        });
      } catch { }
      return;
    }
    if ([10, 100, 1000].includes(count)) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Memulai SkyVote ${count}x...` });
      } catch { }
      spawnPythonTask({
        kind: 'vote',
        label: `SkyVote ${count}x (${state.targetNama})`,
        scriptRelPath: path.join('vote', 'submit_vote.py'),
        args: ['--count', String(count), '--target', state.targetNama, '--yes'],
        chatId,
      }).catch((err) => console.error('[vote error]', err.message));
    }
    return;
  }

  if (data.startsWith('run_trax:')) {
    const count = Number(data.slice('run_trax:'.length));
    if (activeJob) {
      try {
        await tgCall('answerCallbackQuery', {
          callback_query_id: cb.id,
          text: `Masih ada proses berjalan: ${activeJob.label}`,
          show_alert: true,
        });
      } catch { }
      return;
    }
    if ([10, 100, 1000].includes(count)) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Memulai Skytrax ${count}x...` });
      } catch { }
      spawnPythonTask({
        kind: 'trax',
        label: `Skytrax ${count}x`,
        scriptRelPath: path.join('trax', 'submit_survey.py'),
        args: ['--mode', String(count), '--yes', '--allow-non-id', '--tg'],
        chatId,
      }).catch((err) => console.error('[trax error]', err.message));
    }
    return;
  }

  if (data === 'menu:target') {
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Mengambil kuota Booster 1-5...' });
    } catch { }
    const statusData = await fetchBoosterStatuses();
    const menu = buildTargetMenuPayload(statusData);
    await sendText(chatId, menu.text, { reply_markup: menu.reply_markup });
    return;
  }

  if (data === 'menu:status') {
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id });
    } catch { }
    const jobText = activeJob
      ? `Aktif: ${activeJob.label} (${Math.round((Date.now() - activeJob.startedAt) / 1000)}s)`
      : 'Tidak ada proses berjalan.';
    await sendText(chatId, `${jobText}\nTarget SkyVote: ${state.targetNama}`);
    return;
  }

  if (data === 'menu:stop') {
    if (!activeJob || !activeJob.child) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Tidak ada proses berjalan.' });
      } catch { }
      return;
    }
    activeJob.cancelled = true;
    activeJob.child.kill('SIGTERM');
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Menghentikan ${activeJob.label}...` });
    } catch { }
    await sendText(chatId, `Menghentikan ${activeJob.label}...`);
  }
}

async function pollLoop() {
  console.log(`[sky7asli] Bot aktif. Dir: ${BOTSKYTRAX_DIR}`);
  await registerBotCommands();
  while (true) {
    try {
      const updates = await tgCall('getUpdates', {
        offset: updateOffset,
        timeout: 25,
        allowed_updates: ['message', 'callback_query'],
      });
      for (const upd of updates) {
        updateOffset = upd.update_id + 1;
        if (upd.message) {
          await handleMessage(upd.message);
        } else if (upd.callback_query) {
          await handleCallbackQuery(upd.callback_query);
        }
      }
    } catch (err) {
      console.error('[Polling error]', err.message);
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
}

pollLoop();
