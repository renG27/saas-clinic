from odoo import models, fields
import logging

_logger = logging.getLogger(__name__)


class ClinicAppointmentBilling(models.Model):
    """
    Extend clinic.appointment: tambah link ke tagihan
    dan auto-generate draft bill saat appointment selesai.
    """
    _inherit = 'clinic.appointment'

    bill_ids = fields.One2many(
        'clinic.bill', 'appointment_id', string='Tagihan',
    )
    bill_count = fields.Integer(
        compute='_compute_bill_count', string='Jumlah Tagihan',
    )
    has_unpaid_bill = fields.Boolean(
        compute='_compute_bill_count', string='Ada Tagihan Belum Bayar',
    )

    def _compute_bill_count(self):
        for rec in self:
            bills = rec.bill_ids
            rec.bill_count = len(bills)
            rec.has_unpaid_bill = any(b.state == 'draft' for b in bills)

    def _generate_draft_bill(self):
        """
        Dipanggil dari action_done().
        Buat draft bill otomatis dengan:
        - Line 1: biaya konsultasi dokter
        - Line 2+: obat yang ada di medical_plan (jika clinic_emr_saas aktif)
        """
        # Hindari duplikasi: cek apakah sudah ada draft bill
        existing = self.env['clinic.bill'].search([
            ('appointment_id', '=', self.id),
            ('state', '=', 'draft'),
        ], limit=1)
        if existing:
            _logger.info('Draft bill sudah ada untuk appointment %s, skip', self.name)
            return existing

        lines = []

        # Line 1: Biaya konsultasi dokter
        consult_fee = self.doctor_id.consultation_fee or 0.0
        lines.append((0, 0, {
            'description': f'Biaya Konsultasi — Dr. {self.doctor_id.name}',
            'line_type': 'consultation',
            'qty': 1.0,
            'price_unit': consult_fee,
        }))

        bill = self.env['clinic.bill'].create({
            'appointment_id': self.id,
            'patient_id': self.patient_id.id,
            'company_id': self.company_id.id,
            'line_ids': lines,
        })

        _logger.info('Draft bill %s dibuat untuk appointment %s', bill.name, self.name)
        return bill
