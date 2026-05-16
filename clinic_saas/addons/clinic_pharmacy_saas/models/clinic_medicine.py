from odoo import models, fields, api


class ClinicMedicine(models.Model):
    _name = 'clinic.medicine'
    _description = 'Master Data Obat'
    _order = 'name asc'
    _rec_name = 'name'

    name = fields.Char(string='Nama Obat', required=True, index=True)
    company_id = fields.Many2one(
        'res.company', required=True,
        default=lambda self: self.env.company, index=True,
    )
    active = fields.Boolean(default=True)

    sku = fields.Char(string='Kode Obat / SKU')
    generic_name = fields.Char(string='Nama Generik')
    category = fields.Selection([
        ('tablet',    'Tablet / Kapsul'),
        ('sirup',     'Sirup / Suspensi'),
        ('injeksi',   'Injeksi'),
        ('salep',     'Salep / Krim / Gel'),
        ('tetes',     'Tetes Mata / Telinga'),
        ('inhaler',   'Inhaler'),
        ('suppositoria', 'Suppositoria'),
        ('lain',      'Lain-lain'),
    ], string='Kategori', default='tablet')

    uom = fields.Char(string='Satuan', default='Tablet', help='Tablet, Botol, Ampul, Tube, dll.')
    price_sell = fields.Float(string='Harga Jual (Rp)', digits=(12, 0))
    price_buy  = fields.Float(string='Harga Beli (Rp)', digits=(12, 0))
    description = fields.Text(string='Deskripsi / Indikasi')

    # ── Computed stock ────────────────────────────────────────
    total_stock = fields.Float(
        string='Total Stok',
        compute='_compute_total_stock',
        store=False,
    )
    batch_count = fields.Integer(
        string='Jumlah Batch',
        compute='_compute_batch_count',
    )
    has_near_expiry = fields.Boolean(
        string='Ada yang Hampir Kadaluarsa',
        compute='_compute_near_expiry',
    )

    # ── Alert threshold ───────────────────────────────────────
    low_stock_threshold = fields.Float(
        string='Stok Minimum Alert',
        default=10.0,
        help='Tampilkan alert jika stok di bawah nilai ini',
    )

    def _compute_total_stock(self):
        for rec in self:
            batches = self.env['clinic.medicine.batch'].search([
                ('medicine_id', '=', rec.id),
                ('is_expired', '=', False),
            ])
            rec.total_stock = sum(batches.mapped('qty_available'))

    def _compute_batch_count(self):
        Batch = self.env['clinic.medicine.batch']
        for rec in self:
            rec.batch_count = Batch.search_count([('medicine_id', '=', rec.id)])

    def _compute_near_expiry(self):
        from odoo import fields as F
        from datetime import timedelta
        threshold = F.Date.today() + timedelta(days=30)
        for rec in self:
            rec.has_near_expiry = self.env['clinic.medicine.batch'].search_count([
                ('medicine_id', '=', rec.id),
                ('expiry_date', '<=', threshold),
                ('qty_available', '>', 0),
            ]) > 0
