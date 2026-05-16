// GET /status/:clinicId — Status session per klinik
import { Router } from 'express';
import { sessionManager } from '../index.js';

const router = Router();

// GET /status/:clinicId — Status satu klinik
router.get('/:clinicId', (req, res) => {
    const { clinicId } = req.params;
    const status = sessionManager.getSessionStatus(clinicId);
    const session = sessionManager.sessions.get(clinicId);

    res.json({
        clinic_id: clinicId,
        status,
        connected: status === 'connected',
        // Info tambahan jika connected
        ...(session?.socket?.user && {
            wa_name: session.socket.user.name,
            wa_number: session.socket.user.id?.split(':')[0],
        }),
    });
});

// GET /status — Semua session aktif
router.get('/', (req, res) => {
    const sessions = sessionManager.getActiveSessions();
    res.json({
        total: sessions.length,
        sessions,
    });
});

export default router;
