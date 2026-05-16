from odoo import models, fields, api
from odoo.exceptions import ValidationError
import logging

_logger = logging.getLogger(__name__)


class ClinicBill(models.Model):
    _name = 'clinic.bill'
    _description = 'Tagihan Pasien'
    _inherit = ['mail.thread']
    _order = 'create_date desc'
    _rec_name = 'name'

    name = fields.Char(
        string='No. Tagihan', readonly=True, copy=False, default='/',
    )
    company_id = fields.Many2one(
        'res.company', required=True,
        default=lambda self: self.env.company, index=True,
    )
    appointment_id = fields.Many2one(
        'clinic.appointment', ondelete='restrict', index=True,
        string='Appointment',
    )
    patient_id = fields.Many2one(
        'res.partner', required=True,
        domain=[('is_patient', '=', True)],
        string='Pasien',
    )

    state = fields.Selection([
        ('draft', 'Belum Dibayar'),
        ('paid',  'Lunas'),
        ('cancel','Batal'),
    ], default='draft', tracking=True, index=True)

    payment_method = fields.Selection([
        ('cash', 'Tunai'),
        ('qris', 'QRIS / Transfer'),
        ('insurance', 'Asuransi'),
    ], string='Metode Bayar')

    # Idempotency key untuk QRIS callback
    payment_reference = fields.Char(
        string='Referensi Pembayaran',
        index=True,
        copy=False,
        help='Diisi otomatis oleh QRIS gateway. Mencegah pembayaran duplikat.',
    )
    paid_at = fields.Datetime(string='Waktu Bayar', readonly=True)

    # QRIS fields
    qris_code = fields.Text(string='QRIS QR Data', readonly=True)
    qris_expiry = fields.Datetime(string='QRIS Expired', readonly=True)

    line_ids = fields.One2many('clinic.bill.line', 'bill_id', string='Item Tagihan')

    total_amount = fields.Float(
        string='Total', compute='_compute_total', store=True, digits=(12, 0),
    )
    total_display = fields.Char(
        compute='_compute_total_display', string='Total (Rp)',
    )

    _sql_constraints = [
        ('unique_payment_ref', 'UNIQUE(payment_reference)',
         'Referensi pembayaran ini sudah digunakan.'),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.bill') or '/'
        return super().create(vals_list)

    @api.depends('line_ids.subtotal')
    def _compute_total(self):
        for rec in self:
            rec.total_amount = sum(rec.line_ids.mapped('subtotal'))

    @api.depends('total_amount')
    def _compute_total_display(self):
        for rec in self:
            rec.total_display = f"Rp {rec.total_amount:,.0f}".replace(',', '.')

    def action_pay_cash(self):
        for rec in self:
            if rec.state != 'draft':
                raise ValidationError('Tagihan sudah dibayar atau dibatalkan.')
            rec.write({
                'state': 'paid',
                'payment_method': 'cash',
                'paid_at': fields.Datetime.now(),
            })

    def action_cancel(self):
        for rec in self:
            if rec.state == 'paid':
                raise ValidationError('Tagihan yang sudah lunas tidak bisa dibatalkan.')
            rec.write({'state': 'cancel'})

    def action_generate_qris(self):
        """Generate QRIS QR code via payment gateway API."""
        params = self.env['ir.config_parameter'].sudo()
        qris_url = params.get_param('clinic.qris_api_url')
        qris_key = params.get_param('clinic.qris_api_key')
        merchant_id = params.get_param('clinic.qris_merchant_id')

        if not all([qris_url, qris_key, merchant_id]):
            raise ValidationError('Konfigurasi QRIS belum lengkap di Settings.')

        try:
            import requests, uuid
            ref = str(uuid.uuid4())
            resp = requests.post(
                f"{qris_url.rstrip('/')}/qr/create",
                json={
                    'merchant_id': merchant_id,
                    'amount': int(self.total_amount),
                    'reference': ref,
                    'description': f'Pembayaran {self.name} - {self.patient_id.name}',
                },
                headers={'Authorization': f'Bearer {qris_key}'},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            self.write({
                'qris_code': data.get('qr_string') or data.get('qr_data'),
                'qris_expiry': data.get('expired_at'),
                'payment_reference': ref,
                'payment_method': 'qris',
            })
        except Exception as e:
            raise ValidationError(f'Gagal generate QRIS: {e}')


class ClinicBillLine(models.Model):
    _name = 'clinic.bill.line'
    _description = 'Item Tagihan'
    _order = 'sequence, id'

    bill_id = fields.Many2one('clinic.bill', required=True, ondelete='cascade')
    sequence = fields.Integer(default=10)

    description = fields.Char(string='Deskripsi', required=True)
    line_type = fields.Selection([
        ('consultation', 'Biaya Konsultasi'),
        ('medicine',     'Obat'),
        ('action',       'Tindakan'),
        ('other',        'Lain-lain'),
    ], default='consultation')

    qty        = fields.Float(string='Qty', default=1.0)
    price_unit = fields.Float(string='Harga Satuan', digits=(12, 0))
    subtotal   = fields.Float(
        string='Subtotal', compute='_compute_subtotal', store=True, digits=(12, 0),
    )

    # Referensi opsional ke obat
    medicine_id = fields.Many2one('clinic.medicine', string='Obat', ondelete='set null')
    batch_id    = fields.Many2one('clinic.medicine.batch', string='Batch', ondelete='set null')

    @api.depends('qty', 'price_unit')
    def _compute_subtotal(self):
        for rec in self:
            rec.subtotal = rec.qty * rec.price_unit
