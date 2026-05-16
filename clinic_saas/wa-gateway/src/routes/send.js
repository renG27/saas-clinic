// POST /send — Direct send (non-cron path dari Odoo)
import { Router } from 'express';
import { sessionManager, logger } from '../index.js';
import { sendWithHumanEmulation, checkRateLimit } from '../anti-ban.js';

const router = Router();

router.post('/', async (req, res) => {
    const { clinic_id, wa_number, message } = req.body;

    if (!clinic_id || !wa_number || !message) {
        return res.status(400).json({ error: 'clinic_id, wa_number, message wajib diisi' });
    }

    try {
        checkRateLimit(clinic_id);

        const status = sessionManager.getSessionStatus(clinic_id);
        if (status !== 'connected') {
            return res.status(503).json({
                error: `Session klinik ${clinic_id} belum terhubung`,
                status,
            });
        }

        const session = sessionManager.sessions.get(clinic_id);
        const jid = `${wa_number.replace(/[^0-9]/g, '')}@s.whatsapp.net`;

        await sendWithHumanEmulation(session.socket, jid, message, logger);

        res.json({ success: true, clinic_id, wa_number });

    } catch (e) {
        logger.error({ clinic_id, wa_number, err: e.message }, 'Gagal kirim direct message');
        res.status(500).json({ error: e.message });
    }
});

export default router;
