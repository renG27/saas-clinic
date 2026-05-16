// ============================================================
// QUEUE WORKER — Redis BRPOP consumer
// Consume job dari Redis, kirim via Baileys dengan anti-ban
// ============================================================

import Redis from 'ioredis';
import { sendWithHumanEmulation, checkRateLimit, RateLimitError } from './anti-ban.js';

const REDIS_QUEUE_KEY    = 'wa:outbound';
const REDIS_PROCESSING   = 'wa:processing';
const ODOO_STATUS_URL    = process.env.ODOO_CALLBACK_URL;
const ODOO_STATUS_SECRET = process.env.ODOO_CALLBACK_SECRET;
const MAX_RETRY          = 3;

export class QueueWorker {
    constructor(sessionManager, logger) {
        this.sessionManager = sessionManager;
        this.logger = logger;
        this.running = false;
        this.redis = null;
        this.redisSubscriber = null;
    }

    async start() {
        const redisUrl = process.env.REDIS_URL;
        if (!redisUrl) {
            this.logger.warn('REDIS_URL tidak diset — queue worker tidak aktif');
            return;
        }

        try {
            this.redis = new Redis(redisUrl, {
                maxRetriesPerRequest: 3,
                lazyConnect: true,
                retryStrategy: (times) => Math.min(times * 500, 5000),
            });

            // Subscriber terpisah khusus untuk BRPOP (blocking)
            this.redisSubscriber = new Redis(redisUrl, {
                maxRetriesPerRequest: null, // retry terus untuk BRPOP
                lazyConnect: true,
            });

            await this.redis.connect();
            await this.redisSubscriber.connect();

            this.logger.info('Queue worker terhubung ke Redis');
            this.running = true;
            this._consume();
        } catch (e) {
            this.logger.error({ e }, 'Gagal connect ke Redis — worker tidak aktif');
        }
    }

    // ── Main consumer loop ────────────────────────────────────
    async _consume() {
        this.logger.info('Queue worker mulai consume dari Redis');

        while (this.running) {
            try {
                // BRPOP — blocking pop, timeout 5 detik
                // Jika queue kosong, block sampai ada job atau timeout
                const result = await this.redisSubscriber.brpop(REDIS_QUEUE_KEY, 5);

                if (!result) continue;  // timeout, loop ulang

                const [, jobRaw] = result;
                let job;

                try {
                    job = JSON.parse(jobRaw);
                } catch {
                    this.logger.error({ jobRaw }, 'Job JSON tidak valid, skip');
                    continue;
                }

                this.logger.info({ jobId: job.id, clinicId: job.clinic_id }, 'Memproses job WA');
                await this._processJob(job);

            } catch (e) {
                if (this.running) {
                    this.logger.error({ e }, 'Error di queue consumer, retry dalam 2s');
                    await new Promise(r => setTimeout(r, 2000));
                }
            }
        }
    }

    // ── Process single job ────────────────────────────────────
    async _processJob(job) {
        const { id: jobId, clinic_id: clinicId, wa_number, payload_text, retry_count = 0 } = job;

        try {
            // Cek rate limit
            checkRateLimit(clinicId);

            // Cek status session
            const status = this.sessionManager.getSessionStatus(clinicId);
            if (status !== 'connected') {
                throw new Error(`Session ${clinicId} tidak connected (${status})`);
            }

            const session = this.sessionManager.sessions.get(clinicId);
            const jid = this._toJid(wa_number);

            // Kirim dengan human emulation
            await sendWithHumanEmulation(session.socket, jid, payload_text, this.logger);

            this.logger.info({ jobId, clinicId, wa_number }, 'Job berhasil terkirim');
            await this._reportStatus(jobId, 'sent');

        } catch (e) {
            const isRateLimit = e instanceof RateLimitError;
            const newRetry = retry_count + 1;

            this.logger.error({ jobId, clinicId, retry: newRetry, err: e.message }, 'Job gagal');

            if (newRetry < MAX_RETRY) {
                // Re-queue dengan delay backoff
                const delay = isRateLimit
                    ? e.retryAfterMs
                    : Math.min(5000 * Math.pow(2, retry_count), 60000);

                setTimeout(async () => {
                    const updatedJob = { ...job, retry_count: newRetry };
                    await this.redis.lpush(REDIS_QUEUE_KEY, JSON.stringify(updatedJob));
                    this.logger.info({ jobId, delay }, `Job di-requeue setelah ${delay}ms`);
                }, delay);
            } else {
                // Max retry tercapai — mark failed
                await this._reportStatus(jobId, 'failed', e.message);
            }
        }
    }

    // ── Report status ke Odoo ─────────────────────────────────
    async _reportStatus(jobId, status, errorLog = null) {
        if (!ODOO_STATUS_URL) return;

        try {
            const payload = JSON.stringify({ job_id: jobId, status, error_log: errorLog });
            const { createHmac } = await import('crypto');
            const sig = createHmac('sha256', ODOO_STATUS_SECRET || '')
                .update(payload).digest('hex');

            await fetch(ODOO_STATUS_URL, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Hub-Signature-256': `sha256=${sig}`,
                },
                body: payload,
            });
        } catch (e) {
            this.logger.error({ jobId, e }, 'Gagal report status ke Odoo');
        }
    }

    _toJid(phone) {
        const cleaned = phone.replace(/[^0-9]/g, '');
        return `${cleaned}@s.whatsapp.net`;
    }

    stop() {
        this.running = false;
        this.redis?.disconnect();
        this.redisSubscriber?.disconnect();
    }
}
