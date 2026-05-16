// ============================================================
// SESSION MANAGER — Baileys multi-session
// Setiap klinik (company_id) punya session sendiri
// Persistent auth via useMultiFileAuthState
// ============================================================

import makeWASocket, {
    useMultiFileAuthState,
    DisconnectReason,
    fetchLatestBaileysVersion,
    makeCacheableSignalKeyStore,
    makeInMemoryStore,
    Browsers,
} from '@whiskeysockets/baileys';
import { Boom } from '@hapi/boom';
import path from 'path';
import fs from 'fs';
import { EventEmitter } from 'events';

const SESSIONS_DIR = process.env.SESSIONS_DIR || '/app/sessions';
const RECONNECT_DELAY_BASE = 3000;   // ms
const RECONNECT_MAX_DELAY  = 60000;  // ms
const RECONNECT_MAX_RETRIES = 10;

export class SessionManager extends EventEmitter {
    constructor(logger) {
        super();
        this.logger = logger;
        this.sessions = new Map();        // clinicId → { socket, store, state }
        this.reconnectAttempts = new Map(); // clinicId → retry count
        this.qrCallbacks = new Map();     // clinicId → callback(qrBase64)

        // Pastikan folder sessions ada
        fs.mkdirSync(SESSIONS_DIR, { recursive: true });
    }

    // ── Create / reconnect session ─────────────────────────────
    async createSession(clinicId, qrCallback = null) {
        if (this.sessions.has(clinicId)) {
            this.logger.info({ clinicId }, 'Session sudah aktif');
            return this.sessions.get(clinicId);
        }

        if (qrCallback) this.qrCallbacks.set(clinicId, qrCallback);

        return this._initSocket(clinicId);
    }

    async _initSocket(clinicId) {
        const sessionPath = path.join(SESSIONS_DIR, String(clinicId));
        fs.mkdirSync(sessionPath, { recursive: true });

        const { state, saveCreds } = await useMultiFileAuthState(sessionPath);
        const { version } = await fetchLatestBaileysVersion();

        this.logger.info({ clinicId, version }, 'Inisialisasi Baileys socket');

        const store = makeInMemoryStore({
            logger: this.logger.child({ clinicId, module: 'store' }),
        });

        const socket = makeWASocket({
            version,
            logger: this.logger.child({ clinicId, module: 'baileys' }).child({ level: 'silent' }),
            auth: {
                creds: state.creds,
                keys: makeCacheableSignalKeyStore(state.keys, this.logger),
            },
            browser: Browsers.ubuntu('Chrome'),  // emulate desktop Chrome
            markOnlineOnConnect: false,           // jangan tampil online terus
            generateHighQualityLinkPreview: false,
            syncFullHistory: false,
            getMessage: async (key) => {
                if (store) {
                    const msg = await store.loadMessage(key.remoteJid, key.id);
                    return msg?.message || undefined;
                }
                return { conversation: 'placeholder' };
            },
        });

        store.bind(socket.ev);

        // Simpan session
        this.sessions.set(clinicId, { socket, store, state, saveCreds, status: 'connecting' });

        // ── Event handlers ────────────────────────────────────
        socket.ev.on('creds.update', saveCreds);

        socket.ev.on('connection.update', async (update) => {
            await this._handleConnectionUpdate(clinicId, update, socket);
        });

        socket.ev.on('messages.upsert', async ({ messages, type }) => {
            if (type !== 'notify') return;
            for (const msg of messages) {
                if (msg.key.fromMe) continue; // skip pesan dari kita sendiri
                this._handleInbound(clinicId, msg);
            }
        });

        return this.sessions.get(clinicId);
    }

    // ── Connection update handler ─────────────────────────────
    async _handleConnectionUpdate(clinicId, update, socket) {
        const { connection, lastDisconnect, qr } = update;
        const session = this.sessions.get(clinicId);

        if (qr) {
            this.logger.info({ clinicId }, 'QR Code tersedia');
            // Generate base64 QR untuk dikirim ke Odoo
            try {
                const QRCode = (await import('qrcode')).default;
                const qrBase64 = await QRCode.toDataURL(qr);
                const cb = this.qrCallbacks.get(clinicId);
                if (cb) cb(qrBase64);
                this.emit('qr', { clinicId, qr, qrBase64 });
            } catch (e) {
                this.logger.error({ clinicId, e }, 'Gagal generate QR image');
            }
        }

        if (connection === 'open') {
            this.logger.info({ clinicId }, 'Session terhubung ke WhatsApp');
            if (session) session.status = 'connected';
            this.reconnectAttempts.set(clinicId, 0); // reset retry count
            this.emit('connected', { clinicId });
        }

        if (connection === 'close') {
            const statusCode = lastDisconnect?.error instanceof Boom
                ? lastDisconnect.error.output?.statusCode
                : null;

            const shouldReconnect = statusCode !== DisconnectReason.loggedOut;
            this.logger.warn({ clinicId, statusCode, shouldReconnect }, 'Session terputus');

            if (session) session.status = 'disconnected';
            this.sessions.delete(clinicId);
            this.emit('disconnected', { clinicId, statusCode });

            if (shouldReconnect) {
                await this._scheduleReconnect(clinicId);
            } else {
                // Logged out — hapus session files
                this.logger.warn({ clinicId }, 'Session logged out, hapus session files');
                this._deleteSessionFiles(clinicId);
                this.emit('logged_out', { clinicId });
            }
        }
    }

    // ── Exponential backoff reconnect ─────────────────────────
    async _scheduleReconnect(clinicId) {
        const attempts = (this.reconnectAttempts.get(clinicId) || 0) + 1;
        this.reconnectAttempts.set(clinicId, attempts);

        if (attempts > RECONNECT_MAX_RETRIES) {
            this.logger.error({ clinicId, attempts }, 'Max retry tercapai, tidak reconnect');
            this.emit('max_retries', { clinicId });
            return;
        }

        const delay = Math.min(
            RECONNECT_DELAY_BASE * Math.pow(2, attempts - 1),
            RECONNECT_MAX_DELAY
        );
        this.logger.info({ clinicId, attempts, delay }, `Reconnect dalam ${delay}ms`);

        setTimeout(() => {
            this._initSocket(clinicId).catch(e =>
                this.logger.error({ clinicId, e }, 'Gagal reconnect')
            );
        }, delay);
    }

    // ── Handle inbound messages ───────────────────────────────
    _handleInbound(clinicId, msg) {
        const text = msg.message?.conversation
            || msg.message?.extendedTextMessage?.text
            || '';

        const from = msg.key.remoteJid?.replace('@s.whatsapp.net', '');

        this.logger.info({ clinicId, from, text: text.substring(0, 50) }, 'Pesan masuk');
        this.emit('inbound', { clinicId, from, text, raw: msg });

        // Kirim callback ke Odoo
        this._notifyOdooInbound(clinicId, from, text);
    }

    async _notifyOdooInbound(clinicId, from, text) {
        const callbackUrl = process.env.ODOO_CALLBACK_URL;
        const secret = process.env.ODOO_CALLBACK_SECRET;
        if (!callbackUrl) return;

        try {
            const payload = JSON.stringify({ clinic_id: clinicId, from, text, type: 'inbound' });
            const { createHmac } = await import('crypto');
            const sig = createHmac('sha256', secret || '').update(payload).digest('hex');

            await fetch(callbackUrl, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Hub-Signature-256': `sha256=${sig}`,
                },
                body: payload,
            });
        } catch (e) {
            this.logger.error({ clinicId, e }, 'Gagal notify Odoo untuk inbound message');
        }
    }

    // ── Send message (dipanggil oleh QueueWorker / route) ─────
    async sendMessage(clinicId, phoneNumber, text) {
        const session = this.sessions.get(clinicId);
        if (!session || session.status !== 'connected') {
            throw new Error(`Session ${clinicId} tidak terhubung (status: ${session?.status || 'not found'})`);
        }

        // Normalize nomor WA: 628xxx → 628xxx@s.whatsapp.net
        const jid = this._toJid(phoneNumber);
        const { socket } = session;

        await socket.sendMessage(jid, { text });
    }

    // ── Pairing code auth ─────────────────────────────────────
    async requestPairingCode(clinicId, phoneNumber) {
        let session = this.sessions.get(clinicId);
        if (!session) {
            await this._initSocket(clinicId);
            session = this.sessions.get(clinicId);
        }

        const { socket } = session;
        if (!socket.authState.creds.registered) {
            const normalized = phoneNumber.replace(/[^0-9]/g, '');
            const code = await socket.requestPairingCode(normalized);
            this.logger.info({ clinicId, phoneNumber }, 'Pairing code digenerate');
            return code;
        }
        throw new Error('Session sudah terdaftar, tidak perlu pairing code');
    }

    // ── Utils ─────────────────────────────────────────────────
    _toJid(phone) {
        const cleaned = phone.replace(/[^0-9]/g, '');
        return `${cleaned}@s.whatsapp.net`;
    }

    _deleteSessionFiles(clinicId) {
        const sessionPath = path.join(SESSIONS_DIR, String(clinicId));
        fs.rmSync(sessionPath, { recursive: true, force: true });
    }

    getSessionStatus(clinicId) {
        const session = this.sessions.get(clinicId);
        return session ? session.status : 'not_initialized';
    }

    getActiveSessions() {
        return Array.from(this.sessions.entries()).map(([id, s]) => ({
            clinic_id: id,
            status: s.status,
        }));
    }

    async disconnectAll() {
        for (const [clinicId, { socket }] of this.sessions) {
            try {
                await socket.logout();
            } catch {
                // ignore errors saat shutdown
            }
            this.logger.info({ clinicId }, 'Session disconnected');
        }
        this.sessions.clear();
    }
}
