// ============================================================
// PUSH MANAGER — Service Worker registration + VAPID subscribe
// Di-load di semua portal pages via web.assets_frontend
// ============================================================

(function () {
    'use strict';

    // Register Service Worker saat DOM ready
    if ('serviceWorker' in navigator) {
        window.addEventListener('load', async () => {
            try {
                const reg = await navigator.serviceWorker.register('/sw.js', {
                    scope: '/',
                    updateViaCache: 'none',  // selalu cek update SW
                });
                console.log('[PushManager] SW registered, scope:', reg.scope);

                // Expose ke Alpine.js components via window
                window.clinicSwReg = reg;
            } catch (e) {
                console.warn('[PushManager] SW registration failed:', e);
            }
        });
    }

    // Helper: convert VAPID public key dari base64url ke Uint8Array
    window.urlBase64ToUint8Array = function (base64String) {
        const padding = '='.repeat((4 - base64String.length % 4) % 4);
        const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
        const rawData = window.atob(base64);
        return new Uint8Array([...rawData].map(c => c.charCodeAt(0)));
    };
})();
