// ============================================================
// PATIENT QUEUE — Alpine.js component
// Live ETA polling + Web Push registration
// ============================================================

function patientQueue(appointmentId, vapidPublicKey) {
    return {
        appointmentId,
        vapidPublicKey,
        eta: null,
        loading: true,
        pushGranted: false,
        pollInterval: null,
        csrfToken: document.querySelector('meta[name="csrf-token"]')?.content || '',

        async init() {
            if (this.appointmentId) {
                await this.fetchEta();
                // Polling ETA setiap 10 detik
                this.pollInterval = setInterval(() => this.fetchEta(), 10000);
            }
            // Register Web Push jika belum
            await this.initPush();
        },

        destroy() {
            if (this.pollInterval) clearInterval(this.pollInterval);
        },

        async fetchEta() {
            try {
                const resp = await fetch('/api/v1/queue/eta', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': this.csrfToken,
                    },
                    body: JSON.stringify({
                        jsonrpc: '2.0', method: 'call',
                        params: { appointment_id: this.appointmentId },
                    }),
                });
                const data = await resp.json();
                this.eta = data.result;
                this.loading = false;
            } catch {
                this.loading = false;
            }
        },

        // ── Web Push ─────────────────────────────────────────
        async initPush() {
            if (!('serviceWorker' in navigator) || !('PushManager' in window)) return;
            if (!this.vapidPublicKey) return;

            try {
                const reg = await navigator.serviceWorker.ready;
                const existing = await reg.pushManager.getSubscription();

                if (existing) {
                    this.pushGranted = true;
                    return;
                }

                // Minta izin notifikasi
                const perm = await Notification.requestPermission();
                if (perm !== 'granted') return;

                // Subscribe
                const sub = await reg.pushManager.subscribe({
                    userVisibleOnly: true,
                    applicationServerKey: this._urlBase64ToUint8Array(this.vapidPublicKey),
                });

                // Kirim ke Odoo
                await fetch('/api/v1/push/subscribe', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': this.csrfToken,
                    },
                    body: JSON.stringify({
                        jsonrpc: '2.0', method: 'call',
                        params: { subscription: sub.toJSON() },
                    }),
                });
                this.pushGranted = true;

            } catch (e) {
                console.warn('Web Push setup gagal:', e);
            }
        },

        async requestPushPermission() {
            await this.initPush();
        },

        // ── Computed ─────────────────────────────────────────
        get waitDisplay() {
            if (!this.eta) return '...';
            if (this.eta.state === 'in_progress') return 'GILIRAN ANDA!';
            if (this.eta.wait_minutes <= 0) return 'Sebentar lagi';
            return `${this.eta.wait_minutes} menit`;
        },

        get bgColor() {
            if (!this.eta) return 'bg-gray-100';
            if (this.eta.state === 'in_progress') return 'bg-red-500';
            if (this.eta.wait_minutes <= 5) return 'bg-orange-400';
            if (this.eta.wait_minutes <= 15) return 'bg-yellow-300';
            return 'bg-green-400';
        },

        // ── Utils ─────────────────────────────────────────────
        _urlBase64ToUint8Array(base64String) {
            const padding = '='.repeat((4 - base64String.length % 4) % 4);
            const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
            const rawData = window.atob(base64);
            return new Uint8Array([...rawData].map(c => c.charCodeAt(0)));
        },
    };
}
