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
const TRAX_RUN_STATE_PATH = path.join(__dirname, 'trax_run_state.json');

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
const TRAX_MAX_VOTES = 10000;
const TRAX_MIN_HOURS = 1;
const TRAX_MAX_HOURS = 5;
const TRAX_VARIANTS_PER_EMAIL = 10;
const TRAX_WIZARD_TTL_MS = 5 * 60 * 1000;
const TRAX_INITIAL_UPDATE_MS = 15 * 1000;
const TRAX_HEARTBEAT_MS = 60 * 1000;
const VOTE_HEARTBEAT_MS = 2500;
const TRAX_MAX_CONSECUTIVE_FAIL = Number.isFinite(Number(process.env.TRAX_MAX_CONSECUTIVE_FAIL))
  ? Math.max(0, Number(process.env.TRAX_MAX_CONSECUTIVE_FAIL))
  : 20;

function shouldAllowNonId() {
  const raw = (process.env.TRAX_ALLOW_NON_ID || '').trim().toLowerCase();
  if (raw) {
    return ['1', 'true', 'yes', 'on'].includes(raw);
  }
  return !(process.env.SKY_PROXY || '').trim();
}

function checkOutboundIpViaPython(timeoutMs = 7000) {
  return new Promise((resolve) => {
    const guardPath = path.join(BOTSKYTRAX_DIR, 'proxy_guard.py');
    execFile(
      PYTHON_BIN,
      [guardPath, '--allow-non-id'],
      { cwd: BOTSKYTRAX_DIR, timeout: timeoutMs },
      (err, stdout) => {
        const out = String(stdout || '').trim();
        if (out) {
          try {
            const parsed = JSON.parse(out.split(/\r?\n/).pop());
            resolve(parsed);
            return;
          } catch { }
        }
        resolve({ error: err ? err.message : 'Gagal membaca output proxy_guard.py' });
      }
    );
  });
}

function loadTraxRunState() {
  try {
    if (fs.existsSync(TRAX_RUN_STATE_PATH)) {
      const parsed = JSON.parse(fs.readFileSync(TRAX_RUN_STATE_PATH, 'utf8'));
      if (parsed && typeof parsed === 'object' && parsed.active) {
        return parsed;
      }
    }
  } catch (err) {
    console.warn('[TraxRunState] Gagal baca:', err.message);
  }
  return null;
}

function saveTraxRunState(data) {
  try {
    const tmpPath = `${TRAX_RUN_STATE_PATH}.tmp`;
    fs.writeFileSync(tmpPath, JSON.stringify(data, null, 2), 'utf8');
    fs.renameSync(tmpPath, TRAX_RUN_STATE_PATH);
  } catch (err) {
    console.warn('[TraxRunState] Gagal simpan:', err.message);
  }
}

function clearTraxRunState() {
  try {
    if (fs.existsSync(TRAX_RUN_STATE_PATH)) {
      fs.unlinkSync(TRAX_RUN_STATE_PATH);
    }
  } catch (err) {
    console.warn('[TraxRunState] Gagal hapus:', err.message);
  }
}

function computeResumePlan(saved) {
  if (!saved || !saved.active) return null;
  const targetCount = Number(saved.targetCount || 0);
  const done = Number(saved.done || 0);
  const remainingVotes = Math.max(0, targetCount - done);
  if (remainingVotes <= 0) return null;

  const origHours = Number(saved.durationHours || 1) || 1;
  const ratio = targetCount > 0 ? remainingVotes / targetCount : 1;
  const proportional = Math.round(origHours * ratio * 2) / 2;
  const remainingHours = Math.max(TRAX_MIN_HOURS, Math.min(TRAX_MAX_HOURS, proportional || TRAX_MIN_HOURS));

  return {
    targetCount,
    done,
    ok: Number(saved.ok || 0),
    fail: Number(saved.fail || 0),
    remainingVotes,
    remainingHours,
    reason: saved.reason || 'restart',
    circuitBreakerReason: saved.circuitBreakerReason || '',
    chatId: saved.chatId || ALLOWED_USER_ID,
  };
}

function buildTraxResumePromptPayload(plan) {
  const reasonLabel = plan.reason === 'circuit_breaker'
    ? `Auto-stop Circuit Breaker (${plan.circuitBreakerReason || 'gagal beruntun'})`
    : plan.reason === 'error'
      ? 'Terhenti karena error proses'
      : 'Terhenti karena bot / VPS restart';

  const lines = [
    '♻️ Sesi Skytrax Terhenti Terdeteksi',
    `Penyebab : ${reasonLabel}`,
    `Progres  : ${plan.done.toLocaleString('id-ID')} / ${plan.targetCount.toLocaleString('id-ID')} (Berhasil: ${plan.ok.toLocaleString('id-ID')}, Gagal: ${plan.fail.toLocaleString('id-ID')})`,
    `Sisa     : ${plan.remainingVotes.toLocaleString('id-ID')} votes (estimasi durasi: ${formatDurationHours(plan.remainingHours)})`,
    '',
    'Mau lanjutkan sisa vote ini? (Akan masuk ke layar konfirmasi dulu agar bisa cek IP / ubah jam)',
  ];
  return {
    text: lines.join('\n'),
    reply_markup: {
      inline_keyboard: [
        [{ text: `▶️ Lanjutkan Sisa (${plan.remainingVotes.toLocaleString('id-ID')} vote / ${formatDurationHours(plan.remainingHours)})`, callback_data: 'trax_resume:confirm' }],
        [{ text: '🗑️ Abaikan', callback_data: 'trax_resume:dismiss' }],
      ],
    },
  };
}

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
const activeJobs = {
  trax: null,
  vote: null,
  agy: null,
};
let traxWizard = null; // { chatId, messageId, step: 'count'|'duration'|'confirm', count, durationHours, expiresAt }
let updateOffset = 0;

function getRunningJobs() {
  return Object.entries(activeJobs).filter(([, job]) => Boolean(job));
}

function getActiveWizard(chatId) {
  if (!traxWizard) return null;
  if (Date.now() > traxWizard.expiresAt) {
    traxWizard = null;
    return null;
  }
  if (chatId && traxWizard.chatId !== chatId) return null;
  return traxWizard;
}

function clearTraxWizard() {
  traxWizard = null;
}

function formatElapsed(ms) {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  if (hours > 0) {
    return `${hours} jam ${mins} menit`;
  }
  if (mins > 0) {
    return `${mins} menit ${secs} detik`;
  }
  return `${secs} detik`;
}

function formatDurationHours(hours) {
  const num = Number(hours) || 0;
  if (Number.isInteger(num)) return `${num} jam`;
  return `${Number(num.toFixed(2))} jam`;
}

function formatWibTime(epochMs) {
  const d = new Date(epochMs + 7 * 60 * 60 * 1000);
  const hh = String(d.getUTCHours()).padStart(2, '0');
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  return `${hh}:${mm} WIB`;
}

function renderProgressBar(done, total, width = 12) {
  const safeTotal = Math.max(1, Number(total) || 1);
  const clamped = Math.max(0, Math.min(safeTotal, Number(done) || 0));
  const ratio = clamped / safeTotal;
  const filled = Math.round(ratio * width);
  const pct = (ratio * 100).toFixed(1);
  return `[${'█'.repeat(filled)}${'░'.repeat(width - filled)}] ${pct}%`;
}

function parseVoteCountInput(raw) {
  const trimmed = String(raw || '').trim();
  if (!trimmed) return null;
  let normalized = trimmed.replace(/\s+/g, '');
  if (/^\d{1,3}([.,]\d{3})+$/.test(normalized)) {
    normalized = normalized.replace(/[.,]/g, '');
  }
  if (!/^\d+$/.test(normalized)) return null;
  const num = Number(normalized);
  if (!Number.isSafeInteger(num)) return null;
  return num;
}

function parseDurationHoursInput(raw) {
  let trimmed = String(raw || '').trim().toLowerCase();
  trimmed = trimmed.replace(/\s*(jam|j|hours?|hrs?|h)\s*$/i, '').trim();
  trimmed = trimmed.replace(',', '.');
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return null;
  const num = Number(trimmed);
  if (!Number.isFinite(num)) return null;
  return Math.round(num * 100) / 100;
}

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

async function editText(chatId, messageId, text, extra = {}) {
  const clean = stripAnsi(text).trim() || '(Kosong)';
  const clipped = clean.length > 4000 ? clean.slice(0, 3990) + '\n...' : clean;
  try {
    await tgCall('editMessageText', {
      chat_id: chatId,
      message_id: messageId,
      text: clipped,
      disable_web_page_preview: true,
      ...extra,
    });
  } catch (err) {
    if (!String(err.message).includes('message is not modified')) {
      console.warn('[TG editText]', err.message);
    }
  }
}

function buildTraxLiveText(job, stdoutBuf) {
  const now = Date.now();
  const elapsedMs = now - job.startedAt;
  const total = job.total || job.targetCount || 0;
  const done = job.done || 0;
  const ok = job.ok || 0;
  const fail = job.fail || 0;
  const durMs = (job.durationHours || 0) * 3600 * 1000;
  const remainingMs = durMs > 0 ? Math.max(0, durMs - elapsedMs) : 0;
  const speedPerMin = elapsedMs >= 5000 ? (done / (elapsedMs / 60000)).toFixed(1) : '0.0';

  const lines = [
    `[${job.label}] Berjalan`,
    `⏱️ Berjalan: ${formatElapsed(elapsedMs)}${durMs > 0 ? ` / ${formatDurationHours(job.durationHours)}` : ''}`,
  ];
  if (durMs > 0) {
    lines.push(`⏳ Est. Sisa: ${formatElapsed(remainingMs)} (selesai ~${formatWibTime(job.startedAt + durMs)})`);
  }
  if (total > 0) {
    lines.push(`📊 Progres: ${done.toLocaleString('id-ID')} / ${total.toLocaleString('id-ID')} ${renderProgressBar(done, total)}`);
    lines.push(`✅ Berhasil: ${ok.toLocaleString('id-ID')} | ❌ Gagal: ${fail.toLocaleString('id-ID')} | ⚡ ~${speedPerMin}/menit`);
  }
  const tail = stripAnsi(stdoutBuf).trim().split('\n').slice(-8).join('\n');
  if (tail) {
    lines.push('', tail);
  } else {
    lines.push('', 'Menunggu output...');
  }
  lines.push('', '(Update tiap 1 menit • Pantau cepat: /traxstatus)');
  return lines.join('\n');
}

function spawnPythonTask({ kind, label, scriptRelPath, args, chatId, meta = {} }) {
  return new Promise(async (resolve) => {
    const startedAt = Date.now();
    const job = {
      kind,
      child: null,
      starting: true,
      startedAt,
      label,
      cancelled: false,
      targetCount: Number(meta.targetCount || 0),
      durationHours: Number(meta.durationHours || 0),
      done: 0,
      total: Number(meta.targetCount || 0),
      ok: 0,
      fail: 0,
      circuitBreakerReason: null,
      statusMessageId: null,
    };
    activeJobs[kind] = job;

    const persistRunState = (reason = 'running') => {
      if (kind !== 'trax') return;
      saveTraxRunState({
        active: true,
        chatId,
        label,
        targetCount: job.total || job.targetCount,
        durationHours: job.durationHours,
        startedAt,
        done: job.done,
        ok: job.ok,
        fail: job.fail,
        reason,
        circuitBreakerReason: job.circuitBreakerReason || '',
        updatedAt: Date.now(),
      });
    };

    if (kind === 'trax') {
      persistRunState('running');
    }

    let statusMsg = null;
    try {
      statusMsg = await sendText(chatId, `[${label}] Memulai...`);
      job.statusMessageId = statusMsg ? statusMsg.message_id : null;
    } catch (err) {
      activeJobs[kind] = null;
      console.error(`[${kind} sendText start]`, err.message);
      resolve();
      return;
    }

    if (job.cancelled) {
      activeJobs[kind] = null;
      if (statusMsg) {
        await editText(chatId, statusMsg.message_id, `[${label}] Dibatalkan sebelum mulai.`);
      }
      resolve();
      return;
    }

    const scriptPath = path.join(BOTSKYTRAX_DIR, scriptRelPath);
    let stdoutBuf = '';
    let stderrBuf = '';
    let stderrCarry = '';

    const child = spawn(PYTHON_BIN, ['-u', scriptPath, ...args], {
      cwd: path.dirname(scriptPath),
      env: { ...process.env, PYTHONUNBUFFERED: '1', NO_COLOR: '1' },
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    job.child = child;
    job.starting = false;

    child.stdout.on('data', (chunk) => {
      stdoutBuf += chunk.toString('utf8');
      if (stdoutBuf.length > 24000) stdoutBuf = stdoutBuf.slice(-16000);
    });

    child.stderr.on('data', (chunk) => {
      const combined = stderrCarry + chunk.toString('utf8');
      const lines = combined.split(/\r?\n/);
      stderrCarry = lines.pop() || '';
      const kept = [];
      for (const line of lines) {
        const mFull = line.match(/^__TG_PROG__:(\d+)\/(\d+)\|(\d+)\|(\d+)$/);
        if (mFull) {
          job.done = Number(mFull[1]);
          job.total = Number(mFull[2]);
          job.ok = Number(mFull[3]);
          job.fail = Number(mFull[4]);
          continue;
        }
        const mShort = line.match(/^__TG_PROG__:(\d+)\/(\d+)$/);
        if (mShort) {
          job.done = Number(mShort[1]);
          job.total = Number(mShort[2]);
          continue;
        }
        const mAlert = line.match(/^__TG_ALERT__:([^|]+)\|(.*)$/);
        if (mAlert) {
          const alertKind = mAlert[1].trim();
          const alertMsg = mAlert[2].trim();
          if (alertKind === 'CIRCUIT_BREAKER') {
            job.circuitBreakerReason = alertMsg;
            persistRunState('circuit_breaker');
            sendText(
              chatId,
              [
                `⚠️ CIRCUIT BREAKER AKTIF — [${label}]`,
                `Penyebab: ${alertMsg}`,
                `Progres saat berhenti: ${job.done.toLocaleString('id-ID')}/${(job.total || job.targetCount).toLocaleString('id-ID')} (Berhasil: ${job.ok.toLocaleString('id-ID')}, Gagal: ${job.fail.toLocaleString('id-ID')})`,
                'Proses dihentikan otomatis agar tidak buang stok email. Menyimpan checkpoint...',
              ].join('\n')
            ).catch((err) => console.warn('[TG alert]', err.message));
          }
          continue;
        }
        kept.push(line);
      }
      if (kept.length > 0) {
        stderrBuf += kept.join('\n') + '\n';
        if (stderrBuf.length > 8000) stderrBuf = stderrBuf.slice(-4000);
      }
    });

    const pushHeartbeat = () => {
      if (activeJobs[kind] !== job || !statusMsg) return;
      if (kind === 'trax') {
        persistRunState('running');
        editText(chatId, statusMsg.message_id, buildTraxLiveText(job, stdoutBuf));
      } else {
        const elapsed = Math.round((Date.now() - startedAt) / 1000);
        const tail = stripAnsi(stdoutBuf).trim().split('\n').slice(-6).join('\n');
        editText(
          chatId,
          statusMsg.message_id,
          `[${label}] Berjalan (${elapsed}s)...\n\n${tail || 'Menunggu output...'}`
        );
      }
    };

    let initialTimer = null;
    if (kind === 'trax') {
      initialTimer = setTimeout(pushHeartbeat, TRAX_INITIAL_UPDATE_MS);
    }
    const heartbeat = setInterval(
      pushHeartbeat,
      kind === 'trax' ? TRAX_HEARTBEAT_MS : VOTE_HEARTBEAT_MS
    );

    const clearTimers = () => {
      if (initialTimer) clearTimeout(initialTimer);
      clearInterval(heartbeat);
    };

    child.on('error', async (err) => {
      clearTimers();
      if (activeJobs[kind] === job) activeJobs[kind] = null;
      if (kind === 'trax') clearTraxRunState();
      await sendText(chatId, `[${label}] Error menjalankan proses: ${err.message}`);
      resolve();
    });

    child.on('close', async (code) => {
      clearTimers();
      const wasCancelled = Boolean(job.cancelled);
      if (activeJobs[kind] === job) activeJobs[kind] = null;
      const elapsedMs = Date.now() - startedAt;
      const elapsedLabel = formatElapsed(elapsedMs);

      const cleanOut = stripAnsi(stdoutBuf).trim();
      const errTail = stripAnsi(stderrBuf + stderrCarry).trim().split('\n').slice(-6).join('\n');

      if (wasCancelled) {
        if (kind === 'trax') clearTraxRunState();
        const cancelLines = [
          `[${label}] Dihentikan oleh pengguna (${elapsedLabel}).`,
          kind === 'trax' && job.total > 0
            ? `Terkirim: ${job.done.toLocaleString('id-ID')}/${job.total.toLocaleString('id-ID')} (Berhasil: ${job.ok.toLocaleString('id-ID')}, Gagal: ${job.fail.toLocaleString('id-ID')})`
            : '',
          kind === 'trax' ? 'Checkpoint progress.json telah disimpan.' : '',
        ].filter(Boolean).join('\n');
        if (statusMsg) {
          await editText(chatId, statusMsg.message_id, cancelLines);
        }
        if (kind === 'trax') {
          await sendText(chatId, cancelLines);
        }
        resolve();
        return;
      }

      const isCircuitBreaker = Boolean(job.circuitBreakerReason) || code === 3;
      const tail = kind === 'trax'
        ? (cleanOut.length > 3500 ? cleanOut.slice(-3500) : cleanOut)
        : cleanOut.split('\n').slice(-18).join('\n');
      const header = code === 0
        ? `[${label}] SELESAI (${elapsedLabel})`
        : isCircuitBreaker
          ? `[${label}] DIHENTIKAN OTOMATIS — CIRCUIT BREAKER (${elapsedLabel})`
          : `[${label}] GAGAL (exit ${code}, ${elapsedLabel})`;
      const body = [header, tail, errTail ? `STDERR:\n${errTail}` : ''].filter(Boolean).join('\n\n');
      if (kind === 'trax') {
        if (statusMsg) {
          await editText(chatId, statusMsg.message_id, body);
        }
        if (code === 0) {
          clearTraxRunState();
          if (elapsedMs >= 60 * 1000) {
            const shortNotice = [
              header,
              job.total > 0
                ? `Terkirim: ${job.done.toLocaleString('id-ID')}/${job.total.toLocaleString('id-ID')} | Berhasil: ${job.ok.toLocaleString('id-ID')} | Gagal: ${job.fail.toLocaleString('id-ID')}`
                : '',
            ].filter(Boolean).join('\n');
            await sendText(chatId, shortNotice);
          }
        } else if (isCircuitBreaker || (job.done > 0 && job.done < (job.total || job.targetCount))) {
          persistRunState(isCircuitBreaker ? 'circuit_breaker' : 'error');
          const saved = loadTraxRunState();
          const plan = computeResumePlan(saved);
          if (plan) {
            const resumePrompt = buildTraxResumePromptPayload(plan);
            await sendText(chatId, resumePrompt.text, { reply_markup: resumePrompt.reply_markup });
          }
        } else {
          clearTraxRunState();
          const failNotice = [
            header,
            cleanOut ? cleanOut.split('\n').slice(-5).join('\n') : '',
            errTail ? `Error:\n${errTail}` : '',
          ].filter(Boolean).join('\n\n');
          await sendText(chatId, failNotice);
        }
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
    const startedAt = Date.now();
    const job = { kind: 'agy', child: null, starting: true, startedAt, label: 'agy', cancelled: false };
    activeJobs.agy = job;

    let statusMsg = null;
    try {
      statusMsg = await sendText(chatId, '[agy] Memproses...');
    } catch (err) {
      activeJobs.agy = null;
      resolve();
      return;
    }

    if (job.cancelled) {
      activeJobs.agy = null;
      await editText(chatId, statusMsg.message_id, '[agy] Dibatalkan.');
      resolve();
      return;
    }

    const args = ['-p', promptText, '--dangerously-skip-permissions', '--output-format', 'json'];
    if (state.hasAgySession) args.push('-c');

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

    job.child = child;
    job.starting = false;

    child.stdout.on('data', (c) => { stdoutBuf += c.toString('utf8'); });
    child.stderr.on('data', (c) => { stderrBuf += c.toString('utf8'); });

    const heartbeat = setInterval(() => {
      if (activeJobs.agy !== job) return;
      const elapsed = Math.round((Date.now() - startedAt) / 1000);
      editText(chatId, statusMsg.message_id, `[agy] Masih bekerja (${elapsed}s)...`);
    }, 15000);

    child.on('error', async (err) => {
      clearInterval(heartbeat);
      if (activeJobs.agy === job) activeJobs.agy = null;
      await editText(chatId, statusMsg.message_id, `[agy] Gagal menjalankan agy: ${err.message}`);
      resolve();
    });

    child.on('close', async (code) => {
      clearInterval(heartbeat);
      const wasCancelled = Boolean(job.cancelled);
      if (activeJobs.agy === job) activeJobs.agy = null;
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
  let updatedAt = null;
  try {
    if (fs.existsSync(progressPath)) {
      const p = JSON.parse(fs.readFileSync(progressPath, 'utf8'));
      nextIndex = Number(p.next_index || 0);
      totalVotes = Number(p.total_votes_sent || 0);
      updatedAt = p.updated_at || null;
    }
  } catch { }
  try {
    if (fs.existsSync(emailPath)) {
      const e = JSON.parse(fs.readFileSync(emailPath, 'utf8'));
      if (Array.isArray(e)) totalEmails = e.length;
    }
  } catch { }
  const remaining = Math.max(0, totalEmails - nextIndex);
  const maxAvailableVotes = Math.min(TRAX_MAX_VOTES, remaining * TRAX_VARIANTS_PER_EMAIL);
  return { totalVotes, nextIndex, totalEmails, remaining, maxAvailableVotes, updatedAt };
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

function buildTraxCountStepPayload(traxStats) {
  const lines = [
    '📊 Skytrax Survey — Langkah 1/3 (Jumlah Vote)',
    `Total terkirim: ${traxStats.totalVotes.toLocaleString('id-ID')} votes`,
    `Sisa email: ${traxStats.remaining.toLocaleString('id-ID')}/${traxStats.totalEmails.toLocaleString('id-ID')} (maks. ${traxStats.maxAvailableVotes.toLocaleString('id-ID')} votes)`,
    '',
    `Ketik jumlah vote manual (1 – ${TRAX_MAX_VOTES.toLocaleString('id-ID')}) atau pilih cepat di bawah:`,
  ];
  return {
    text: lines.join('\n'),
    reply_markup: {
      inline_keyboard: [
        [
          { text: '100', callback_data: 'trax_wiz:count:100' },
          { text: '500', callback_data: 'trax_wiz:count:500' },
          { text: '1.000', callback_data: 'trax_wiz:count:1000' },
        ],
        [
          { text: '2.500', callback_data: 'trax_wiz:count:2500' },
          { text: '5.000', callback_data: 'trax_wiz:count:5000' },
          { text: '10.000', callback_data: 'trax_wiz:count:10000' },
        ],
        [{ text: '❌ Batal', callback_data: 'trax_wiz:cancel' }],
      ],
    },
  };
}

function buildTraxDurationStepPayload(count) {
  const baseEmails = Math.ceil(count / TRAX_VARIANTS_PER_EMAIL);
  const lines = [
    '⏱️ Skytrax Survey — Langkah 2/3 (Durasi Voting)',
    `Jumlah vote dipilih: ${count.toLocaleString('id-ID')} votes (${baseEmails.toLocaleString('id-ID')} base email)`,
    '',
    `Ketik durasi voting manual (${TRAX_MIN_HOURS} – ${TRAX_MAX_HOURS} jam, mis. 2 atau 1.5) atau pilih cepat di bawah:`,
  ];
  return {
    text: lines.join('\n'),
    reply_markup: {
      inline_keyboard: [
        [
          { text: '1 Jam', callback_data: 'trax_wiz:dur:1' },
          { text: '2 Jam', callback_data: 'trax_wiz:dur:2' },
          { text: '3 Jam', callback_data: 'trax_wiz:dur:3' },
        ],
        [
          { text: '4 Jam', callback_data: 'trax_wiz:dur:4' },
          { text: '5 Jam', callback_data: 'trax_wiz:dur:5' },
        ],
        [
          { text: '⬅️ Kembali', callback_data: 'trax_wiz:back_count' },
          { text: '❌ Batal', callback_data: 'trax_wiz:cancel' },
        ],
      ],
    },
  };
}

function buildTraxConfirmStepPayload(count, durationHours, traxStats, ipInfo = null) {
  const baseEmails = Math.ceil(count / TRAX_VARIANTS_PER_EMAIL);
  const totalSeconds = durationHours * 3600;
  const votesPerMin = count / (durationHours * 60);
  const avgIntervalSec = totalSeconds / count;
  const etaWib = formatWibTime(Date.now() + totalSeconds * 1000);
  const intervalText = avgIntervalSec >= 60
    ? `~${(avgIntervalSec / 60).toFixed(1)} menit/vote`
    : `~${avgIntervalSec.toFixed(1)} detik/vote`;

  const allowNonId = shouldAllowNonId();
  let ipLine = '• IP Keluar    : (tidak terdeteksi)';
  if (ipInfo && ipInfo.ip) {
    const country = String(ipInfo.country || '?').toUpperCase();
    const city = ipInfo.city ? ` - ${ipInfo.city}` : '';
    const isId = country === 'ID';
    if (isId) {
      ipLine = `• IP Keluar    : ${ipInfo.ip} (${country}${city}) ✅`;
    } else if (allowNonId) {
      ipLine = `• IP Keluar    : ${ipInfo.ip} (${country}${city}) ⚠️ non-ID diizinkan`;
    } else {
      ipLine = `• IP Keluar    : ${ipInfo.ip} (${country}${city}) 🚫 BUKAN ID (akan diblokir IP Guard!)`;
    }
  } else if (ipInfo && ipInfo.error) {
    ipLine = `• IP Keluar    : ⚠️ gagal cek cepat (${String(ipInfo.error).slice(0, 40)})`;
  }

  const lines = [
    '✅ Konfirmasi Skytrax — Langkah 3/3',
    '',
    `• Jumlah Vote  : ${count.toLocaleString('id-ID')} votes`,
    `• Base Email   : ${baseEmails.toLocaleString('id-ID')} email (sisa: ${traxStats.remaining.toLocaleString('id-ID')})`,
    `• Durasi       : ${formatDurationHours(durationHours)}`,
    `• Kecepatan    : ~${votesPerMin.toFixed(1)} vote/menit (${intervalText}, jitter acak ±25%)`,
    `• Est. Selesai : ~${etaWib}`,
    ipLine,
    `• IP Guard     : ${allowNonId ? 'Bypass (--allow-non-id)' : 'Strict IP Indonesia (ID)'}`,
    TRAX_MAX_CONSECUTIVE_FAIL > 0
      ? `• Auto-Stop    : jika ${TRAX_MAX_CONSECUTIVE_FAIL}x gagal berturut-turut`
      : '• Auto-Stop    : nonaktif',
    '• Update Live  : awal 15 detik, lalu tiap 1 menit (/traxstatus)',
    '• Background   : tidak memblokir /vote maupun chat agy',
    '',
    'Klik Gas untuk mulai atau Kembali untuk ubah pengaturan:',
  ];

  return {
    text: lines.join('\n'),
    reply_markup: {
      inline_keyboard: [
        [{ text: '🚀 Gas', callback_data: 'trax_wiz:gas' }],
        [
          { text: '⬅️ Kembali', callback_data: 'trax_wiz:back_dur' },
          { text: '❌ Batal', callback_data: 'trax_wiz:cancel' },
        ],
      ],
    },
  };
}

function buildTraxStatusPayload() {
  const traxStats = readTraxStats();
  const job = activeJobs.trax;
  if (!job) {
    const lines = [
      '📊 Status Skytrax: IDLE',
      'Tidak ada proses Skytrax yang sedang berjalan.',
      '',
      `Total terkirim (akumulasi): ${traxStats.totalVotes.toLocaleString('id-ID')} votes`,
      `Sisa email: ${traxStats.remaining.toLocaleString('id-ID')}/${traxStats.totalEmails.toLocaleString('id-ID')}`,
      traxStats.updatedAt ? `Update terakhir: ${traxStats.updatedAt}` : '',
    ].filter(Boolean);
    return {
      text: lines.join('\n'),
      reply_markup: {
        inline_keyboard: [
          [{ text: '🚀 Mulai /trax', callback_data: 'trax_wiz:start' }],
        ],
      },
    };
  }

  const now = Date.now();
  const elapsedMs = now - job.startedAt;
  const total = job.total || job.targetCount || 0;
  const done = job.done || 0;
  const ok = job.ok || 0;
  const fail = job.fail || 0;
  const durMs = (job.durationHours || 0) * 3600 * 1000;
  const remainingMs = durMs > 0 ? Math.max(0, durMs - elapsedMs) : 0;
  const speedPerMin = elapsedMs >= 5000 ? (done / (elapsedMs / 60000)).toFixed(1) : '0.0';

  const lines = [
    `📊 Status Skytrax: BERJALAN`,
    `Mode: ${job.label}`,
    '',
    `⏱️ Sudah berjalan : ${formatElapsed(elapsedMs)}${durMs > 0 ? ` / ${formatDurationHours(job.durationHours)}` : ''}`,
    durMs > 0
      ? `⏳ Est. sisa waktu: ${formatElapsed(remainingMs)} (selesai ~${formatWibTime(job.startedAt + durMs)})`
      : '',
    `📨 Submit         : ${done.toLocaleString('id-ID')} / ${total.toLocaleString('id-ID')}`,
    `📈 Progres        : ${renderProgressBar(done, total)}`,
    `✅ Berhasil: ${ok.toLocaleString('id-ID')} | ❌ Gagal: ${fail.toLocaleString('id-ID')}`,
    `⚡ Kecepatan      : ~${speedPerMin} vote/menit`,
    `🕒 Dicek pukul    : ${formatWibTime(now)}`,
  ].filter(Boolean);

  return {
    text: lines.join('\n'),
    reply_markup: {
      inline_keyboard: [
        [
          { text: '🔄 Refresh', callback_data: 'trax_status:refresh' },
          { text: '🛑 Stop Trax', callback_data: 'trax_status:stop' },
        ],
      ],
    },
  };
}

function stopJobByKind(kind) {
  const job = activeJobs[kind];
  if (!job) return null;
  job.cancelled = true;
  if (job.child) {
    try {
      job.child.kill('SIGTERM');
    } catch (err) {
      console.warn(`[stopJob ${kind}]`, err.message);
    }
  }
  return job;
}

function launchTraxJob(chatId, count, durationHours) {
  const label = `Skytrax ${count.toLocaleString('id-ID')}x (${formatDurationHours(durationHours)})`;
  const args = [
    '--count', String(count),
    '--duration-hours', String(durationHours),
    '--max-consecutive-fail', String(TRAX_MAX_CONSECUTIVE_FAIL),
    '--yes',
    '--tg',
  ];
  if (shouldAllowNonId()) {
    args.push('--allow-non-id');
  }
  spawnPythonTask({
    kind: 'trax',
    label,
    scriptRelPath: path.join('trax', 'submit_survey.py'),
    args,
    chatId,
    meta: { targetCount: count, durationHours },
  }).catch((err) => console.error('[trax error]', err.message));
}

async function openTraxWizard(chatId) {
  const trax = readTraxStats();
  if (trax.remaining <= 0) {
    await sendText(chatId, 'Stok email di trax/email.json sudah habis.');
    return;
  }
  const payload = buildTraxCountStepPayload(trax);
  const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
  traxWizard = {
    chatId,
    messageId: sent ? sent.message_id : null,
    step: 'count',
    count: null,
    durationHours: null,
    expiresAt: Date.now() + TRAX_WIZARD_TTL_MS,
  };
}

async function registerBotCommands() {
  try {
    await tgCall('setMyCommands', {
      commands: [
        { command: 'start', description: 'Buka menu utama SkyVote & Skytrax' },
        { command: 'vote', description: 'Jalankan SkyVote (10 / 100 / 1000)' },
        { command: 'trax', description: 'Jalankan Skytrax (1-10.000 vote, 1-5 jam)' },
        { command: 'traxstatus', description: 'Cek progres & durasi Skytrax berjalan' },
        { command: 'target', description: 'Cek kuota & pilih Booster 1-5' },
        { command: 'status', description: 'Cek semua proses aktif, target & sisa email' },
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
    const wiz = getActiveWizard(chatId);
    if (wiz) {
      const lower = text.toLowerCase();
      if (lower === 'batal' || lower === 'cancel') {
        clearTraxWizard();
        await sendText(chatId, 'Pengaturan Skytrax dibatalkan.');
        return;
      }

      if (wiz.step === 'count') {
        const count = parseVoteCountInput(text);
        if (count === null || count < 1 || count > TRAX_MAX_VOTES) {
          await sendText(
            chatId,
            `Input tidak valid. Masukkan angka jumlah vote antara 1 sampai ${TRAX_MAX_VOTES.toLocaleString('id-ID')} (atau ketik "batal").`
          );
          return;
        }
        const trax = readTraxStats();
        const neededBase = Math.ceil(count / TRAX_VARIANTS_PER_EMAIL);
        if (neededBase > trax.remaining) {
          await sendText(
            chatId,
            `Sisa email tidak cukup (${trax.remaining.toLocaleString('id-ID')} email, maks. ${trax.maxAvailableVotes.toLocaleString('id-ID')} votes). Masukkan angka lebih kecil.`
          );
          return;
        }
        wiz.count = count;
        wiz.step = 'duration';
        wiz.expiresAt = Date.now() + TRAX_WIZARD_TTL_MS;
        const payload = buildTraxDurationStepPayload(count);
        const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
        wiz.messageId = sent ? sent.message_id : wiz.messageId;
        return;
      }

      if (wiz.step === 'duration') {
        if (lower === 'kembali' || lower === 'back') {
          const trax = readTraxStats();
          wiz.step = 'count';
          wiz.expiresAt = Date.now() + TRAX_WIZARD_TTL_MS;
          const payload = buildTraxCountStepPayload(trax);
          const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
          wiz.messageId = sent ? sent.message_id : wiz.messageId;
          return;
        }
        const hours = parseDurationHoursInput(text);
        if (hours === null || hours < TRAX_MIN_HOURS || hours > TRAX_MAX_HOURS) {
          await sendText(
            chatId,
            `Durasi tidak valid. Masukkan angka antara ${TRAX_MIN_HOURS} sampai ${TRAX_MAX_HOURS} jam (mis. 2 atau 1.5), atau ketik "kembali"/"batal".`
          );
          return;
        }
        wiz.durationHours = hours;
        wiz.step = 'confirm';
        wiz.expiresAt = Date.now() + TRAX_WIZARD_TTL_MS;
        const trax = readTraxStats();
        const ipInfo = await checkOutboundIpViaPython();
        const payload = buildTraxConfirmStepPayload(wiz.count, wiz.durationHours, trax, ipInfo);
        const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
        wiz.messageId = sent ? sent.message_id : wiz.messageId;
        return;
      }

      if (wiz.step === 'confirm') {
        if (lower === 'kembali' || lower === 'back') {
          wiz.step = 'duration';
          wiz.expiresAt = Date.now() + TRAX_WIZARD_TTL_MS;
          const payload = buildTraxDurationStepPayload(wiz.count);
          const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
          wiz.messageId = sent ? sent.message_id : wiz.messageId;
          return;
        }
        if (lower === 'gas') {
          if (activeJobs.trax) {
            clearTraxWizard();
            await sendText(chatId, `Skytrax masih berjalan: ${activeJobs.trax.label}. Cek /traxstatus atau /stop trax.`);
            return;
          }
          const { count, durationHours } = wiz;
          clearTraxWizard();
          launchTraxJob(chatId, count, durationHours);
          return;
        }
        await sendText(chatId, 'Klik tombol 🚀 Gas, ⬅️ Kembali, atau ❌ Batal (atau ketik "gas" / "kembali" / "batal").');
        return;
      }
    }

    if (activeJobs.agy) {
      await sendText(chatId, `Masih ada proses agy berjalan. Gunakan /stop agy jika ingin membatalkan.`);
      return;
    }
    runAgyPrompt(text, chatId).catch((err) => console.error('[agy error]', err.message));
    return;
  }

  // Command baru membatalkan wizard yang menggantung
  clearTraxWizard();

  const parts = text.split(/\s+/);
  const cmd = parts[0].split('@')[0].toLowerCase();
  const arg = parts[1] || '';
  const arg2 = parts[2] || '';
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
        '/trax — Jalankan Skytrax (input manual 1–10.000 vote & 1–5 jam)',
        '/traxstatus — Pantau durasi berjalan & progres Skytrax',
        '/target — Cek kuota & pilih Booster 1–5',
        '/status — Cek semua proses aktif, target & sisa email',
        '/stop — Hentikan proses berjalan (/stop trax|vote|agy)',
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

  if (cmd === '/traxstatus') {
    const payload = buildTraxStatusPayload();
    await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
    return;
  }

  if (cmd === '/status') {
    const trax = readTraxStats();
    const running = getRunningJobs();
    const jobText = running.length > 0
      ? running
        .map(([kind, job]) => {
          const prog = kind === 'trax' && job.total > 0
            ? ` | ${job.done.toLocaleString('id-ID')}/${job.total.toLocaleString('id-ID')}`
            : '';
          return `• [${kind}] ${job.label} (${formatElapsed(Date.now() - job.startedAt)}${prog})`;
        })
        .join('\n')
      : 'Tidak ada proses berjalan.';
    await sendText(
      chatId,
      [
        running.length > 0 ? 'Proses aktif:' : '',
        jobText,
        '',
        `Target SkyVote: ${state.targetNama}`,
        `Skytrax: ${trax.totalVotes.toLocaleString('id-ID')} votes | Sisa email: ${trax.remaining.toLocaleString('id-ID')}`,
      ].filter((v, idx, arr) => v !== '' || (idx > 0 && arr[idx - 1] !== '')).join('\n')
    );
    return;
  }

  if (cmd === '/stop') {
    const targetKind = arg.toLowerCase();
    const running = getRunningJobs();
    if (running.length === 0) {
      await sendText(chatId, 'Tidak ada proses yang sedang berjalan.');
      return;
    }
    if (targetKind === 'all') {
      const stopped = [];
      for (const [k] of running) {
        const j = stopJobByKind(k);
        if (j) stopped.push(j.label);
      }
      await sendText(chatId, `Menghentikan semua proses: ${stopped.join(', ')}...`);
      return;
    }
    if (['trax', 'vote', 'agy'].includes(targetKind)) {
      const j = stopJobByKind(targetKind);
      if (!j) {
        await sendText(chatId, `Tidak ada proses ${targetKind} yang sedang berjalan.`);
        return;
      }
      await sendText(chatId, `Menghentikan ${j.label}...`);
      return;
    }
    if (running.length === 1) {
      const [onlyKind] = running[0];
      const j = stopJobByKind(onlyKind);
      await sendText(chatId, `Menghentikan ${j.label}...`);
      return;
    }
    const rows = running.map(([k, j]) => [
      { text: `🛑 Stop ${j.label}`, callback_data: `stop_job:${k}` },
    ]);
    rows.push([{ text: '🛑 Stop Semua', callback_data: 'stop_job:all' }]);
    await sendText(chatId, 'Ada beberapa proses aktif. Pilih mana yang ingin dihentikan:', {
      reply_markup: { inline_keyboard: rows },
    });
    return;
  }

  if (cmd === '/vote') {
    if (activeJobs.vote) {
      await sendText(chatId, `Masih ada proses SkyVote berjalan: ${activeJobs.vote.label}. Gunakan /stop vote terlebih dahulu.`);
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
    if (activeJobs.trax) {
      const payload = buildTraxStatusPayload();
      await sendText(
        chatId,
        `Skytrax masih berjalan. Pantau di bawah atau hentikan terlebih dahulu:\n\n${payload.text}`,
        { reply_markup: payload.reply_markup }
      );
      return;
    }

    if (!arg) {
      await openTraxWizard(chatId);
      return;
    }

    const count = parseVoteCountInput(arg);
    if (count === null || count < 1 || count > TRAX_MAX_VOTES) {
      await sendText(chatId, `Jumlah vote harus angka 1 – ${TRAX_MAX_VOTES.toLocaleString('id-ID')}. Contoh: /trax atau /trax 2500 4`);
      return;
    }
    const trax = readTraxStats();
    if (Math.ceil(count / TRAX_VARIANTS_PER_EMAIL) > trax.remaining) {
      await sendText(chatId, `Sisa email tidak cukup (maks. ${trax.maxAvailableVotes.toLocaleString('id-ID')} votes).`);
      return;
    }

    if (!arg2) {
      const payload = buildTraxDurationStepPayload(count);
      const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
      traxWizard = {
        chatId,
        messageId: sent ? sent.message_id : null,
        step: 'duration',
        count,
        durationHours: null,
        expiresAt: Date.now() + TRAX_WIZARD_TTL_MS,
      };
      return;
    }

    const hours = parseDurationHoursInput(arg2);
    if (hours === null || hours < TRAX_MIN_HOURS || hours > TRAX_MAX_HOURS) {
      await sendText(chatId, `Durasi harus antara ${TRAX_MIN_HOURS} – ${TRAX_MAX_HOURS} jam. Contoh: /trax 2500 4`);
      return;
    }

    const ipInfo = await checkOutboundIpViaPython();
    const payload = buildTraxConfirmStepPayload(count, hours, trax, ipInfo);
    const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
    traxWizard = {
      chatId,
      messageId: sent ? sent.message_id : null,
      step: 'confirm',
      count,
      durationHours: hours,
      expiresAt: Date.now() + TRAX_WIZARD_TTL_MS,
    };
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
  const msgId = cb.message ? cb.message.message_id : null;

  if (data.startsWith('set_target:')) {
    const newTarget = data.slice('set_target:'.length).trim();
    if (newTarget) {
      state.targetNama = newTarget;
      saveState(state);
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Target diubah ke ${newTarget}` });
      } catch { }
      if (msgId) {
        const statusData = await fetchBoosterStatuses();
        const menu = buildTargetMenuPayload(statusData);
        await editText(chatId, msgId, menu.text, { reply_markup: menu.reply_markup });
      }
    }
    return;
  }

  if (data.startsWith('run_vote:')) {
    const count = Number(data.slice('run_vote:'.length));
    if (activeJobs.vote) {
      try {
        await tgCall('answerCallbackQuery', {
          callback_query_id: cb.id,
          text: `Masih ada SkyVote berjalan: ${activeJobs.vote.label}`,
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

  if (data === 'trax_wiz:start') {
    if (activeJobs.trax) {
      try {
        await tgCall('answerCallbackQuery', {
          callback_query_id: cb.id,
          text: `Skytrax masih berjalan: ${activeJobs.trax.label}`,
          show_alert: true,
        });
      } catch { }
      return;
    }
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id });
    } catch { }
    await openTraxWizard(chatId);
    return;
  }

  if (data === 'trax_wiz:cancel') {
    clearTraxWizard();
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Dibatalkan.' });
    } catch { }
    if (msgId) {
      await editText(chatId, msgId, '❌ Pengaturan Skytrax dibatalkan.');
    }
    return;
  }

  if (data.startsWith('trax_wiz:count:')) {
    const count = Number(data.slice('trax_wiz:count:'.length));
    if (activeJobs.trax) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Skytrax sedang berjalan.', show_alert: true });
      } catch { }
      return;
    }
    const trax = readTraxStats();
    if (!Number.isInteger(count) || count < 1 || count > TRAX_MAX_VOTES) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Jumlah vote tidak valid.', show_alert: true });
      } catch { }
      return;
    }
    if (Math.ceil(count / TRAX_VARIANTS_PER_EMAIL) > trax.remaining) {
      try {
        await tgCall('answerCallbackQuery', {
          callback_query_id: cb.id,
          text: `Sisa email tidak cukup (maks. ${trax.maxAvailableVotes} votes).`,
          show_alert: true,
        });
      } catch { }
      return;
    }
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Dipilih: ${count.toLocaleString('id-ID')} votes` });
    } catch { }
    const payload = buildTraxDurationStepPayload(count);
    traxWizard = {
      chatId,
      messageId: msgId,
      step: 'duration',
      count,
      durationHours: null,
      expiresAt: Date.now() + TRAX_WIZARD_TTL_MS,
    };
    if (msgId) {
      await editText(chatId, msgId, payload.text, { reply_markup: payload.reply_markup });
    } else {
      const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
      traxWizard.messageId = sent ? sent.message_id : null;
    }
    return;
  }

  if (data === 'trax_wiz:back_count') {
    const trax = readTraxStats();
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Kembali ke input jumlah vote' });
    } catch { }
    const payload = buildTraxCountStepPayload(trax);
    traxWizard = {
      chatId,
      messageId: msgId,
      step: 'count',
      count: null,
      durationHours: null,
      expiresAt: Date.now() + TRAX_WIZARD_TTL_MS,
    };
    if (msgId) {
      await editText(chatId, msgId, payload.text, { reply_markup: payload.reply_markup });
    }
    return;
  }

  if (data.startsWith('trax_wiz:dur:')) {
    const wiz = getActiveWizard(chatId);
    if (!wiz || !wiz.count) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Sesi wizard habis. Ketik /trax lagi.', show_alert: true });
      } catch { }
      return;
    }
    const hours = Number(data.slice('trax_wiz:dur:'.length));
    if (!Number.isFinite(hours) || hours < TRAX_MIN_HOURS || hours > TRAX_MAX_HOURS) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Durasi tidak valid.', show_alert: true });
      } catch { }
      return;
    }
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Durasi: ${formatDurationHours(hours)} (mengecek IP...)` });
    } catch { }
    wiz.durationHours = hours;
    wiz.step = 'confirm';
    wiz.expiresAt = Date.now() + TRAX_WIZARD_TTL_MS;
    const trax = readTraxStats();
    const ipInfo = await checkOutboundIpViaPython();
    const payload = buildTraxConfirmStepPayload(wiz.count, wiz.durationHours, trax, ipInfo);
    if (msgId) {
      await editText(chatId, msgId, payload.text, { reply_markup: payload.reply_markup });
    } else {
      const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
      wiz.messageId = sent ? sent.message_id : wiz.messageId;
    }
    return;
  }

  if (data === 'trax_wiz:back_dur') {
    const wiz = getActiveWizard(chatId);
    if (!wiz || !wiz.count) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Sesi wizard habis. Ketik /trax lagi.', show_alert: true });
      } catch { }
      return;
    }
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Kembali ke pilihan durasi' });
    } catch { }
    wiz.step = 'duration';
    wiz.expiresAt = Date.now() + TRAX_WIZARD_TTL_MS;
    const payload = buildTraxDurationStepPayload(wiz.count);
    if (msgId) {
      await editText(chatId, msgId, payload.text, { reply_markup: payload.reply_markup });
    }
    return;
  }

  if (data === 'trax_wiz:gas') {
    const wiz = getActiveWizard(chatId);
    if (!wiz || !wiz.count || !wiz.durationHours) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Sesi konfirmasi habis. Ketik /trax lagi.', show_alert: true });
      } catch { }
      return;
    }
    if (activeJobs.trax) {
      clearTraxWizard();
      try {
        await tgCall('answerCallbackQuery', {
          callback_query_id: cb.id,
          text: `Skytrax masih berjalan: ${activeJobs.trax.label}`,
          show_alert: true,
        });
      } catch { }
      return;
    }
    const { count, durationHours } = wiz;
    clearTraxWizard();
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Gas! Memulai ${count.toLocaleString('id-ID')} votes...` });
    } catch { }
    if (msgId) {
      await editText(
        chatId,
        msgId,
        `🚀 Skytrax dikonfirmasi: ${count.toLocaleString('id-ID')} votes dalam ${formatDurationHours(durationHours)}.\nPantau progres kapan saja lewat /traxstatus.`
      );
    }
    launchTraxJob(chatId, count, durationHours);
    return;
  }

  if (data === 'trax_resume:dismiss') {
    clearTraxRunState();
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Sesi tertunda diabaikan.' });
    } catch { }
    if (msgId) {
      await editText(chatId, msgId, '🗑️ Sesi Skytrax tertunda diabaikan.');
    }
    return;
  }

  if (data === 'trax_resume:confirm') {
    if (activeJobs.trax) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Skytrax sedang berjalan.', show_alert: true });
      } catch { }
      return;
    }
    const saved = loadTraxRunState();
    const plan = computeResumePlan(saved);
    if (!plan) {
      clearTraxRunState();
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Tidak ada sesi tertunda.', show_alert: true });
      } catch { }
      return;
    }
    const trax = readTraxStats();
    const resumeCount = Math.min(plan.remainingVotes, trax.maxAvailableVotes);
    if (resumeCount < 1) {
      clearTraxRunState();
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Stok email habis.', show_alert: true });
      } catch { }
      return;
    }
    clearTraxRunState();
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Menyiapkan konfirmasi lanjutan...' });
    } catch { }
    const ipInfo = await checkOutboundIpViaPython();
    const payload = buildTraxConfirmStepPayload(resumeCount, plan.remainingHours, trax, ipInfo);
    traxWizard = {
      chatId,
      messageId: msgId,
      step: 'confirm',
      count: resumeCount,
      durationHours: plan.remainingHours,
      expiresAt: Date.now() + TRAX_WIZARD_TTL_MS,
    };
    if (msgId) {
      await editText(chatId, msgId, payload.text, { reply_markup: payload.reply_markup });
    } else {
      const sent = await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
      traxWizard.messageId = sent ? sent.message_id : null;
    }
    return;
  }

  if (data === 'trax_status:refresh') {
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Diperbarui' });
    } catch { }
    const payload = buildTraxStatusPayload();
    if (msgId) {
      await editText(chatId, msgId, payload.text, { reply_markup: payload.reply_markup });
    } else {
      await sendText(chatId, payload.text, { reply_markup: payload.reply_markup });
    }
    return;
  }

  if (data === 'trax_status:stop') {
    const j = stopJobByKind('trax');
    if (!j) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Skytrax sudah tidak berjalan.' });
      } catch { }
      return;
    }
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Menghentikan ${j.label}...` });
    } catch { }
    await sendText(chatId, `Menghentikan ${j.label} (menyimpan checkpoint)...`);
    return;
  }

  if (data.startsWith('stop_job:')) {
    const target = data.slice('stop_job:'.length);
    if (target === 'all') {
      const running = getRunningJobs();
      const stopped = [];
      for (const [k] of running) {
        const j = stopJobByKind(k);
        if (j) stopped.push(j.label);
      }
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: stopped.length ? 'Menghentikan semua...' : 'Tidak ada proses.' });
      } catch { }
      if (stopped.length) {
        await sendText(chatId, `Menghentikan semua proses: ${stopped.join(', ')}...`);
      }
      return;
    }
    const j = stopJobByKind(target);
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: j ? `Menghentikan ${j.label}...` : 'Sudah berhenti.' });
    } catch { }
    if (j) {
      await sendText(chatId, `Menghentikan ${j.label}...`);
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
    const running = getRunningJobs();
    const jobText = running.length > 0
      ? running.map(([k, j]) => `• [${k}] ${j.label} (${formatElapsed(Date.now() - j.startedAt)})`).join('\n')
      : 'Tidak ada proses berjalan.';
    await sendText(chatId, `${jobText}\nTarget SkyVote: ${state.targetNama}`);
    return;
  }

  if (data === 'menu:stop') {
    const running = getRunningJobs();
    if (running.length === 0) {
      try {
        await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: 'Tidak ada proses berjalan.' });
      } catch { }
      return;
    }
    const stopped = [];
    for (const [k] of running) {
      const j = stopJobByKind(k);
      if (j) stopped.push(j.label);
    }
    try {
      await tgCall('answerCallbackQuery', { callback_query_id: cb.id, text: `Menghentikan ${stopped.join(', ')}...` });
    } catch { }
    await sendText(chatId, `Menghentikan ${stopped.join(', ')}...`);
  }
}

async function checkPendingTraxResumeOnStartup() {
  const saved = loadTraxRunState();
  const plan = computeResumePlan(saved);
  if (!plan) {
    if (saved) clearTraxRunState();
    return;
  }
  const resumePrompt = buildTraxResumePromptPayload(plan);
  try {
    await sendText(plan.chatId || ALLOWED_USER_ID, resumePrompt.text, {
      reply_markup: resumePrompt.reply_markup,
    });
  } catch (err) {
    console.warn('[Startup resume notify]', err.message);
  }
}

async function pollLoop() {
  console.log(`[sky7asli] Bot aktif. Dir: ${BOTSKYTRAX_DIR}`);
  await registerBotCommands();
  await checkPendingTraxResumeOnStartup();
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
