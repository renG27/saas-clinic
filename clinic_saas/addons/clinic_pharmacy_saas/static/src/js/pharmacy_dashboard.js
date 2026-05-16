function pharmacyDashboard(state) {
    return {
        csrfToken: state.csrf_token,
        stockIn: { medicine_id: null, medicine_search: '', batch_number: '', expiry_date: '', qty: 1 },
        medicineResults: [],
        stockInMsg: null,
        stockInMsgType: 'success',
        searchTimeout: null,

        init() {},

        async searchMedicine() {
            clearTimeout(this.searchTimeout);
            if (this.stockIn.medicine_search.length < 2) {
                this.medicineResults = [];
                return;
            }
            this.searchTimeout = setTimeout(async () => {
                const resp = await this._post('/pharmacy/api/search',
                    { query: this.stockIn.medicine_search });
                this.medicineResults = resp.medicines || [];
            }, 300);
        },

        selectMedicine(m) {
            this.stockIn.medicine_id = m.id;
            this.stockIn.medicine_search = m.name;
            this.medicineResults = [];
        },

        async submitStockIn() {
            const result = await this._post('/pharmacy/stock/in', {
                medicine_id: this.stockIn.medicine_id,
                batch_number: this.stockIn.batch_number,
                expiry_date: this.stockIn.expiry_date,
                qty: this.stockIn.qty,
            });
            if (result.success) {
                this.stockInMsg = `Stok diterima! Sisa: ${result.qty_available}`;
                this.stockInMsgType = 'success';
                this.stockIn = { medicine_id: null, medicine_search: '', batch_number: '', expiry_date: '', qty: 1 };
                setTimeout(() => location.reload(), 2000);
            } else {
                this.stockInMsg = result.error || 'Gagal menyimpan';
                this.stockInMsgType = 'error';
            }
            setTimeout(() => { this.stockInMsg = null; }, 4000);
        },

        async markAsLoss(batchId, qty) {
            if (!confirm(`Hapus stok ${qty} unit dari batch ini sebagai barang rusak/kadaluarsa?`)) return;
            const result = await this._post('/pharmacy/stock/out', {
                batch_id: batchId, qty, note: 'Dibuang — kadaluarsa',
            });
            if (result.success) {
                alert('Stok berhasil dihapus');
                location.reload();
            }
        },

        async _post(url, body) {
            const resp = await fetch(url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken },
                body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: body }),
            });
            const data = await resp.json();
            return data.result || {};
        },
    };
}
