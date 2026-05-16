// GET/POST /session/:clinicId — QR Code dan Pairing Code auth
import { Router } from 'express';
import { sessionManager, logger } from '../index.js';

const router = Router();

// GET /session/:clinicId/qr — Start session dan dapatkan QR
router.get('/:clinicId/qr', async (req, res) => {
    const { clinicId } = req.params;

    // Set header SSE agar Odoo bisa stream QR refresh
    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');

    let qrSent = false;

    try {
        await sessionManager.createSession(clinicId, (qrBase64) => {
            // Callback dipanggil setiap kali QR baru tersedia
            res.write(`data: ${JSON.stringify({ type: 'qr', qr: qrBase64 })}\n\n`);
            qrSent = true;
        });

        // Listener untuk connected event
        const onConnected = ({ clinicId: id }) => {
            if (String(id) === String(clinicId)) {
                res.write(`data: ${JSON.stringify({ type: 'connected' })}\n\n`);
                res.end();
                cleanup();
            }
        };

        const onLoggedOut = ({ clinicId: id }) => {
            if (String(id) === String(clinicId)) {
                res.write(`data: ${JSON.stringify({ type: 'logged_out' })}\n\n`);
                res.end();
                cleanup();
            }
        };

        function cleanup() {
            sessionManager.off('connected', onConnected);
            sessionManager.off('logged_out', onLoggedOut);
        }

        sessionManager.on('connected', onConnected);
        sessionManager.on('logged_out', onLoggedOut);

        // Timeout 2 menit jika QR tidak di-scan
        const timeout = setTimeout(() => {
            if (!qrSent) {
                res.write(`data: ${JSON.stringify({ type: 'timeout' })}\n\n`);
            }
            res.end();
            cleanup();
        }, 120000);

        req.on('close', () => {
            clearTimeout(timeout);
            cleanup();
        });

    } catch (e) {
        logger.error({ clinicId, err: e.message }, 'Gagal create session untuk QR');
        res.write(`data: ${JSON.stringify({ type: 'error', message: e.message })}\n\n`);
        res.end();
    }
});

// POST /session/:clinicId/pair — Request pairing code
router.post('/:clinicId/pair', async (req, res) => {
    const { clinicId } = req.params;
    const { phone_number } = req.body;

    if (!phone_number) {
        return res.status(400).json({ error: 'phone_number wajib diisi (format: 628xxx)' });
    }

    try {
        const code = await sessionManager.requestPairingCode(clinicId, phone_number);
        res.json({ success: true, pairing_code: code, clinic_id: clinicId });
    } catch (e) {
        logger.error({ clinicId, err: e.message }, 'Gagal generate pairing code');
        res.status(500).json({ error: e.message });
    }
});

// DELETE /session/:clinicId — Logout dan hapus session
router.delete('/:clinicId', async (req, res) => {
    const { clinicId } = req.params;

    try {
        const session = sessionManager.sessions.get(clinicId);
        if (session) {
            await session.socket.logout();
            sessionManager.sessions.delete(clinicId);
        }
        res.json({ success: true, message: `Session ${clinicId} dihapus` });
    } catch (e) {
        logger.error({ clinicId, err: e.message }, 'Gagal logout session');
        res.status(500).json({ error: e.message });
    }
});

export default router;
