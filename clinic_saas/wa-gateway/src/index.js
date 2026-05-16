// ============================================================
// CLINIC WA GATEWAY — Entry Point
// Express server + session manager + queue worker
// ============================================================

import express from 'express';
import pino from 'pino';
import { SessionManager } from './session-manager.js';
import { QueueWorker } from './queue-worker.js';
import sendRouter from './routes/send.js';
import sessionRouter from './routes/session.js';
import statusRouter from './routes/status.js';

// ── Logger ───────────────────────────────────────────────────
export const logger = pino({
    level: process.env.LOG_LEVEL || 'info',
    transport: process.env.NODE_ENV !== 'production'
        ? { target: 'pino-pretty', options: { colorize: true } }
        : undefined,
});

// ── Global session manager (singleton) ───────────────────────
export const sessionManager = new SessionManager(logger);

// ── Express app ──────────────────────────────────────────────
const app = express();
app.use(express.json({ limit: '1mb' }));

// ── API Auth middleware ───────────────────────────────────────
// Semua request dari Odoo harus bawa header Authorization: Bearer <secret>
const API_SECRET = process.env.API_SECRET;
if (!API_SECRET) {
    logger.error('API_SECRET tidak diset! Keluar.');
    process.exit(1);
}

function requireApiAuth(req, res, next) {
    // Health check tidak perlu auth
    if (req.path === '/health') return next();

    const authHeader = req.headers.authorization || '';
    const token = authHeader.replace('Bearer ', '').trim();
    if (token !== API_SECRET) {
        logger.warn({ ip: req.ip, path: req.path }, 'Unauthorized request ditolak');
        return res.status(401).json({ error: 'Unauthorized' });
    }
    next();
}
app.use(requireApiAuth);

// ── Routes ───────────────────────────────────────────────────
app.use('/send', sendRouter);
app.use('/session', sessionRouter);
app.use('/status', statusRouter);

// Health check
app.get('/health', (req, res) => {
    const sessions = sessionManager.getActiveSessions();
    res.json({
        status: 'ok',
        version: '1.0.0',
        active_sessions: sessions.length,
        sessions,
        uptime: process.uptime(),
    });
});

// 404 handler
app.use((req, res) => {
    res.status(404).json({ error: 'Not found' });
});

// Error handler
app.use((err, req, res, next) => {
    logger.error(err, 'Unhandled error');
    res.status(500).json({ error: 'Internal server error' });
});

// ── Start ─────────────────────────────────────────────────────
const PORT = parseInt(process.env.PORT || '3000', 10);

app.listen(PORT, '0.0.0.0', async () => {
    logger.info(`WA Gateway berjalan di port ${PORT}`);

    // Start queue worker (Redis consumer)
    const worker = new QueueWorker(sessionManager, logger);
    await worker.start();

    logger.info('Queue worker aktif — menunggu job dari Redis');
});

// ── Graceful shutdown ─────────────────────────────────────────
process.on('SIGTERM', async () => {
    logger.info('SIGTERM diterima, shutting down gracefully...');
    await sessionManager.disconnectAll();
    process.exit(0);
});

process.on('SIGINT', async () => {
    logger.info('SIGINT diterima, shutting down gracefully...');
    await sessionManager.disconnectAll();
    process.exit(0);
});
