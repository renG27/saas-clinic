// ============================================================
// ASSISTANT BOARD — Alpine.js component
// Real-time via SSE + action buttons
// ============================================================

function assistantBoard(initialState) {
    return {
        queue: initialState.queue || [],
        today: initialState.today,
        companyId: initialState.company_id,
        csrfToken: initialState.csrf_token,
        loading: false,
        notification: null,
        eventSource: null,

        init() {
            this.connectSSE();
        },

        // ── SSE Connection ──────────────────────────────────
        connectSSE() {
            if (this.eventSource) {
                this.eventSource.close();
            }

            this.eventSource = new EventSource('/api/v1/queue/stream');

            this.eventSource.onmessage = (e) => {
                try {
                    const data = JSON.parse(e.data);
                    if (data.queue) {
                        this.queue = data.queue;
                    }
                } catch {}
            };

            this.eventSource.onerror = () => {
                // Reconnect setelah 5 detik jika SSE putus
                this.eventSource.close();
                setTimeout(() => this.connectSSE(), 5000);
            };

            // Cleanup saat komponen di-destroy
            this.$watch('$el', () => {
                if (!document.contains(this.$el)) {
                    this.eventSource?.close();
                }
            });
        },

        // ── Actions ──────────────────────────────────────────
        async callPatient(appointmentId) {
            await this._post('/assistant/appointment/call', { appointment_id: appointmentId });
            this.showNotification('Pasien dipanggil!', 'success');
        },

        async doneAppointment(appointmentId) {
            await this._post('/assistant/appointment/done', { appointment_id: appointmentId });
            this.showNotification('Appointment selesai', 'success');
        },

        async noShowAppointment(appointmentId) {
            if (!confirm('Tandai sebagai tidak hadir?')) return;
            await this._post('/assistant/appointment/no_show', { appointment_id: appointmentId });
        },

        async createWalkin(patientId, doctorId) {
            const result = await this._post('/assistant/walkin/create', {
                patient_id: patientId,
                doctor_id: doctorId,
            });
            if (result.success) {
                this.showNotification(`Walk-in: No. Antrean ${result.queue_number}`, 'success');
            }
        },

        // ── Utils ─────────────────────────────────────────────
        async _post(url, body) {
            this.loading = true;
            try {
                const resp = await fetch(url, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': this.csrfToken,
                    },
                    body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: body }),
                });
                const data = await resp.json();
                return data.result || {};
            } catch (e) {
                this.showNotification('Gagal. Coba lagi.', 'error');
                return {};
            } finally {
                this.loading = false;
            }
        },

        showNotification(message, type = 'info') {
            this.notification = { message, type };
            setTimeout(() => { this.notification = null; }, 3000);
        },

        // ── State helpers ─────────────────────────────────────
        getStateLabel(state) {
            const labels = {
                waiting: 'Menunggu',
                in_progress: 'Diperiksa',
                done: 'Selesai',
            };
            return labels[state] || state;
        },

        getElapsedMinutes(inProgressSince) {
            if (!inProgressSince) return 0;
            const since = new Date(inProgressSince);
            return Math.floor((Date.now() - since.getTime()) / 60000);
        },

        get waitingCount() {
            return this.queue.filter(a => a.state === 'waiting').length;
        },

        get inProgressCount() {
            return this.queue.filter(a => a.state === 'in_progress').length;
        },
    };
}
