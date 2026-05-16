from odoo import models, fields, api
from odoo.exceptions import ValidationError
import logging

_logger = logging.getLogger(__name__)


class ClinicStockMove(models.Model):
    _name = 'clinic.stock.move'
    _description = 'Mutasi Stok Obat'
    _order = 'date desc'

    company_id = fields.Many2one(
        'res.company', required=True,
        default=lambda self: self.env.company, index=True,
    )
    batch_id = fields.Many2one(
        'clinic.medicine.batch', required=True, ondelete='restrict',
        string='Batch Obat', index=True,
    )
    medicine_id = fields.Many2one(
        related='batch_id.medicine_id', store=True, string='Obat',
    )
    move_type = fields.Selection([
        ('in',   'Masuk (Pembelian/Terima)'),
        ('out',  'Keluar (Digunakan)'),
        ('loss', 'Hilang/Rusak/Expired'),
    ], string='Tipe Mutasi', required=True)

    qty = fields.Float(string='Jumlah', required=True)
    date = fields.Datetime(string='Tanggal', default=fields.Datetime.now, index=True)
    note = fields.Char(string='Keterangan')

    # Link ke appointment jika keluar karena diresepkan
    appointment_id = fields.Many2one(
        'clinic.appointment', ondelete='set null', index=True,
        string='Appointment',
    )

    # ── Validasi dan update stok saat create ─────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('qty', 0) <= 0:
                raise ValidationError('Jumlah mutasi harus lebih dari 0.')

            batch = self.env['clinic.medicine.batch'].browse(vals['batch_id'])
            move_type = vals.get('move_type')
            qty = vals['qty']

            if move_type in ('out', 'loss'):
                if batch.qty_available < qty:
                    raise ValidationError(
                        f'Stok tidak mencukupi untuk batch {batch.batch_number}. '
                        f'Tersedia: {batch.qty_available}, diminta: {qty}.'
                    )
                batch.qty_available -= qty
            elif move_type == 'in':
                if batch.qty_initial == 0:
                    # Set initial stock saat pertama masuk
                    batch.qty_initial = qty
                batch.qty_available += qty

        return super().create(vals_list)
