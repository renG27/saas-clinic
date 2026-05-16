// ============================================================
// ANTI-BAN ENGINE — Human Emulation
// Semua teknik untuk meminimalisir deteksi spam oleh Meta
// ============================================================

// ── Random delay ─────────────────────────────────────────────
// Jeda acak sebelum kirim pesan — hindari pola robot
export function randomDelay(minMs = 3000, maxMs = 8000) {
    const ms = Math.floor(Math.random() * (maxMs - minMs + 1)) + minMs;
    return new Promise(resolve => setTimeout(resolve, ms));
}

// ── Simulate typing presence ──────────────────────────────────
// Kirim sinyal "sedang mengetik" sebelum pesan dikirim
export async function simulateTyping(socket, jid, durationMs = null) {
    // Durasi mengetik sebanding panjang pesan, tapi dibatasi
    const typing_duration = durationMs || Math.floor(Math.random() * 2000) + 1000;

    try {
        await socket.sendPresenceUpdate('composing', jid);
        await new Promise(resolve => setTimeout(resolve, typing_duration));
        await socket.sendPresenceUpdate('paused', jid);
    } catch {
        // Tidak fatal jika gagal update presence
    }
}

// ── Tambahkan karakter unik ke pesan ─────────────────────────
// Zero-width space + timestamp agar hash setiap pesan unik
// Mencegah WA mendeteksi pesan identik (hash spam detection)
export function addUniqueSuffix(text) {
    const zws = '\u200B';          // zero-width space — tidak terlihat user
    const ts  = Date.now().toString(36);  // timestamp base36 (pendek)
    return `${text}${zws}${ts}`;
}

// ── Rate limiter per session ──────────────────────────────────
// Batasi jumlah pesan per menit per nomor pengirim
const messageCounters = new Map();  // clinicId → { count, resetAt }
const MAX_PER_MINUTE = 20;

export function checkRateLimit(clinicId) {
    const now = Date.now();
    const counter = messageCounters.get(clinicId) || { count: 0, resetAt: now + 60000 };

    if (now > counter.resetAt) {
        // Reset counter setiap menit
        counter.count = 0;
        counter.resetAt = now + 60000;
    }

    counter.count++;
    messageCounters.set(clinicId, counter);

    if (counter.count > MAX_PER_MINUTE) {
        const waitMs = counter.resetAt - now;
        throw new RateLimitError(`Rate limit tercapai untuk clinic ${clinicId}. Tunggu ${Math.ceil(waitMs/1000)}s`, waitMs);
    }
}

export class RateLimitError extends Error {
    constructor(message, retryAfterMs) {
        super(message);
        this.name = 'RateLimitError';
        this.retryAfterMs = retryAfterMs;
    }
}

// ── Send dengan full human emulation ─────────────────────────
// Fungsi utama yang menggabungkan semua teknik anti-ban
export async function sendWithHumanEmulation(socket, jid, text, logger) {
    // 1. Random delay sebelum mulai
    await randomDelay(3000, 8000);

    // 2. Simulate typing
    await simulateTyping(socket, jid);

    // 3. Tambahkan suffix unik
    const finalText = addUniqueSuffix(text);

    // 4. Kirim pesan
    const result = await socket.sendMessage(jid, { text: finalText });

    logger?.debug({ jid, msgId: result?.key?.id }, 'Pesan terkirim');
    return result;
}
