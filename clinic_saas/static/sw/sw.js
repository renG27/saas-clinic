// ============================================================
// CLINIC SAAS — Service Worker
// Harus di-serve dari /sw.js (root domain) via nginx
// Scope: seluruh domain
// ============================================================

const SW_VERSION = 'clinic-sw-v1';
const CACHE_NAME = `${SW_VERSION}-cache`;

// ── Install ──────────────────────────────────────────────────
self.addEventListener('install', (event) => {
    console.log('[SW] Installing', SW_VERSION);
    // Skip waiting agar update langsung aktif
    self.skipWaiting();
});

// ── Activate ─────────────────────────────────────────────────
self.addEventListener('activate', (event) => {
    console.log('[SW] Activating', SW_VERSION);
    event.waitUntil(
        Promise.all([
            // Claim semua client yang sudah ada
            self.clients.claim(),
            // Hapus cache lama
            caches.keys().then(keys =>
                Promise.all(
                    keys
                        .filter(key => key !== CACHE_NAME)
                        .map(key => caches.delete(key))
                )
            ),
        ])
    );
});

// ── Push Event — saat Odoo kirim Web Push ────────────────────
self.addEventListener('push', (event) => {
    if (!event.data) return;

    let payload;
    try {
        payload = event.data.json();
    } catch {
        payload = { title: 'Klinik', body: event.data.text() };
    }

    const { title, body, appointment_id, type = 'info', url = '/patient/dashboard' } = payload;

    // Pilih icon & badge berdasarkan type
    const iconMap = {
        'call':    '/web/static/src/img/clinic-call-icon.png',
        'reminder':'/web/static/src/img/clinic-reminder-icon.png',
        'info':    '/web/static/src/img/clinic-icon.png',
    };

    const options = {
        body,
        icon:  iconMap[type] || iconMap.info,
        badge: '/web/static/src/img/clinic-badge.png',
        tag:   appointment_id ? `appt-${appointment_id}` : 'clinic-notif',
        renotify: true,
        requireInteraction: type === 'call',   // Notif panggilan tidak auto-dismiss
        vibrate: type === 'call' ? [200, 100, 200, 100, 200] : [200],
        data: { url, appointment_id, type },
        actions: type === 'call' ? [
            { action: 'view', title: 'Lihat Antrean' },
        ] : [],
    };

    event.waitUntil(
        self.registration.showNotification(title, options)
    );
});

// ── Notification Click ────────────────────────────────────────
self.addEventListener('notificationclick', (event) => {
    event.notification.close();

    const { url } = event.notification.data || {};
    const targetUrl = url || '/patient/dashboard';

    event.waitUntil(
        clients.matchAll({ type: 'window', includeUncontrolled: true })
            .then(clientList => {
                // Fokus ke tab yang sudah ada jika ada
                for (const client of clientList) {
                    if (client.url.includes(self.location.origin) && 'focus' in client) {
                        client.focus();
                        client.navigate(targetUrl);
                        return;
                    }
                }
                // Tidak ada tab — buka baru
                if (clients.openWindow) {
                    return clients.openWindow(targetUrl);
                }
            })
    );
});

// ── Push Subscription Change ──────────────────────────────────
// Dipanggil browser jika subscription berubah (misal: browser update)
self.addEventListener('pushsubscriptionchange', (event) => {
    event.waitUntil(
        self.registration.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: self.VAPID_PUBLIC_KEY,
        })
        .then(subscription => {
            // Re-register ke Odoo
            return fetch('/api/v1/push/subscribe', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ subscription }),
            });
        })
    );
});
