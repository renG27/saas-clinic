// ============================================================
// CASHIER POS — Alpine.js component
// ============================================================

function cashierPos(initialState) {
    return {
        bills: initialState.bills || [],
        selectedBill: null,
        processing: false,
        qrisUrl: null,
        notification: null,
        today: new Date().toLocaleDateString('id-ID', { weekday:'long', day:'numeric', month:'long', year:'numeric' }),
        csrfToken: document.querySelector('meta[name="csrf-token"]')?.content || '',
        pollInterval: null,

        init() {
            // Poll status QRIS setiap 5 detik jika ada transaksi pending
            this.pollInterval = setInterval(() => {
                if (this.qrisUrl && this.selectedBill) {
                    this.checkQrisStatus();
                }
            }, 5000);
        },

        destroy() {
            if (this.pollInterval) clearInterval(this.pollInterval);
        },

        selectBill(bill) {
            this.selectedBill = bill;
            this.qrisUrl = null;
        },

        async payBill(method) {
            if (!this.selectedBill || this.processing) return;
            this.processing = true;
            try {
                const result = await this._post('/cashier/bill/pay', {
                    bill_id: this.selectedBill.id,
                    method,
                });
                if (result.success) {
                    this.bills = this.bills.filter(b => b.id !== this.selectedBill.id);
                    this.selectedBill = null;
                    this.qrisUrl = null;
                    this.showNotification('Pembayaran berhasil!', 'success');
                }
            } finally {
                this.processing = false;
            }
        },

        async requestQris() {
            if (!this.selectedBill || this.processing) return;
            this.processing = true;
            try {
                const result = await this._post('/cashier/bill/qris', {
                    bill_id: this.selectedBill.id,
                });
                if (result.qr_url) {
                    this.qrisUrl = result.qr_url;
                    this.showNotification('QR Code siap. Minta pasien scan.', 'info');
                }
            } finally {
                this.processing = false;
            }
        },

        async checkQrisStatus() {
            if (!this.selectedBill) return;
            const result = await this._post('/cashier/bill/qris/status', {
                bill_id: this.selectedBill.id,
            });
            if (result.paid) {
                this.bills = this.bills.filter(b => b.id !== this.selectedBill.id);
                this.selectedBill = null;
                this.qrisUrl = null;
                this.showNotification('Pembayaran QRIS dikonfirmasi!', 'success');
            }
        },

        async _post(url, body) {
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
        },

        formatRp(amount) {
            return new Intl.NumberFormat('id-ID', {
                style: 'currency', currency: 'IDR', minimumFractionDigits: 0,
            }).format(amount);
        },

        showNotification(message, type = 'info') {
            this.notification = { message, type };
            setTimeout(() => { this.notification = null; }, 4000);
        },
    };
}
