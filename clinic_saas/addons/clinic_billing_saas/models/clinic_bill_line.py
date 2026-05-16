from odoo import models, fields, api


class ClinicBillLine(models.Model):
    _name = 'clinic.bill.line'
    _description = 'Clinic Bill Line'
    _order = 'sequence, id'

    bill_id = fields.Many2one(
        'clinic.bill', required=True, ondelete='cascade', index=True,
    )
    sequence = fields.Integer(default=10)

    description = fields.Char(string='Deskripsi', required=True)
    item_type = fields.Selection([
        ('consultation', 'Biaya Konsultasi'),
        ('medicine',     'Obat'),
        ('action',       'Tindakan Medis'),
        ('other',        'Lain-lain'),
    ], string='Tipe', default='other')

    qty = fields.Float(string='Qty', default=1.0)
    price_unit = fields.Float(string='Harga Satuan (Rp)')
    subtotal = fields.Float(
        string='Subtotal',
        compute='_compute_subtotal', store=True,
    )

    # Relasi opsional ke batch obat (jika dari pharmacy)
    medicine_batch_id = fields.Many2one(
        'clinic.medicine.batch', string='Batch Obat', ondelete='set null',
    )

    @api.depends('qty', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.price_unit
