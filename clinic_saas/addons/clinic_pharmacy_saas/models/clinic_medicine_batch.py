from odoo import models, fields, api
from datetime import timedelta
import logging

_logger = logging.getLogger(__name__)


class ClinicMedicineBatch(models.Model):
    _name = 'clinic.medicine.batch'
    _description = 'Batch Obat (Lot + Expiry)'
    _order = 'expiry_date asc'
    _rec_name = 'display_name'

    medicine_id = fields.Many2one(
        'clinic.medicine', required=True, ondelete='cascade', index=True,
        string='Obat',
    )
    company_id = fields.Many2one(
        'res.company', required=True,
        default=lambda self: self.env.company, index=True,
    )
    batch_number = fields.Char(string='No. Batch / Lot', required=True)
    expiry_date  = fields.Date(string='Tanggal Kadaluarsa', required=True, index=True)
    qty_available = fields.Float(string='Stok Tersedia', default=0.0)
    qty_initial   = fields.Float(string='Stok Awal', readonly=True)

    # ── Alert flags ───────────────────────────────────────────
    is_expired = fields.Boolean(
        string='Sudah Kadaluarsa',
        compute='_compute_expiry_status', store=True,
    )
    is_near_expiry = fields.Boolean(
        string='Hampir Kadaluarsa (≤30 hari)',
        compute='_compute_expiry_status', store=True,
    )
    days_to_expiry = fields.Integer(
        string='Sisa Hari',
        compute='_compute_expiry_status', store=True,
    )
    alert_sent = fields.Boolean(
        string='Alert Terkirim',
        default=False,
        help='Mencegah duplikasi alert expiry',
    )

    display_name = fields.Char(compute='_compute_display_name')

    _sql_constraints = [
        ('unique_batch_per_company', 'UNIQUE(medicine_id, batch_number, company_id)',
         'Nomor batch sudah ada untuk obat ini.'),
    ]

    @api.depends('expiry_date')
    def _compute_expiry_status(self):
        today = fields.Date.today()
        threshold = today + timedelta(days=30)
        for rec in self:
            if not rec.expiry_date:
                rec.is_expired = rec.is_near_expiry = False
                rec.days_to_expiry = 0
                continue
            delta = (rec.expiry_date - today).days
            rec.days_to_expiry   = delta
            rec.is_expired       = delta < 0
            rec.is_near_expiry   = 0 <= delta <= 30

    @api.depends('medicine_id', 'batch_number')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"{rec.medicine_id.name or ''} [{rec.batch_number}]"

    # ── Cron: expiry alert ────────────────────────────────────
    @api.model
    def _check_expiry_alerts(self):
        """
        Cron harian: cari batch yang akan kadaluarsa ≤30 hari
        dan belum dikirim alertnya. Kirim ke manager klinik.
        """
        today = fields.Date.today()
        threshold = today + timedelta(days=30)

        near_expiry = self.search([
            ('expiry_date', '>=', today),
            ('expiry_date', '<=', threshold),
            ('qty_available', '>', 0),
            ('alert_sent', '=', False),
        ])

        for batch in near_expiry:
            # Kirim internal message ke chatter obat
            batch.medicine_id.message_post(
                body=(
                    f'⚠️ Alert Expiry: Batch <b>{batch.batch_number}</b> '
                    f'obat <b>{batch.medicine_id.name}</b> akan kadaluarsa '
                    f'pada <b>{batch.expiry_date}</b> '
                    f'({batch.days_to_expiry} hari lagi). '
                    f'Stok tersisa: {batch.qty_available} {batch.medicine_id.uom}.'
                ),
                message_type='notification',
            )
            batch.alert_sent = True
            _logger.info('Expiry alert sent for batch %s (medicine: %s)',
                         batch.batch_number, batch.medicine_id.name)

        # Juga cari yang sudah expired tapi stok masih ada
        expired = self.search([
            ('expiry_date', '<', today),
            ('qty_available', '>', 0),
        ])
        if expired:
            _logger.warning('%d batch sudah expired tapi masih ada stok!', len(expired))

    # ── Low stock cron ────────────────────────────────────────
    @api.model
    def _check_low_stock_alerts(self):
        """Cron harian: cari obat yang stoknya di bawah threshold."""
        medicines = self.env['clinic.medicine'].search([('active', '=', True)])
        for med in medicines:
            if med.total_stock <= med.low_stock_threshold and med.total_stock >= 0:
                med.message_post(
                    body=(
                        f'⚠️ Stok Menipis: <b>{med.name}</b> tersisa '
                        f'<b>{med.total_stock} {med.uom}</b> '
                        f'(batas minimum: {med.low_stock_threshold}).'
                    ),
                    message_type='notification',
                )
