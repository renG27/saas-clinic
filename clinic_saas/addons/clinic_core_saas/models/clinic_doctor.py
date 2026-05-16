from odoo import models, fields, api


class ClinicDoctor(models.Model):
    _inherit = 'hr.employee'

    # ── Doctor flag ───────────────────────────────────────────
    is_doctor = fields.Boolean(
        string='Adalah Dokter',
        default=False,
        index=True,
    )

    # ── Profil dokter ─────────────────────────────────────────
    specialty = fields.Char(string='Spesialisasi')
    license_number = fields.Char(string='Nomor STR/SIP')
    consultation_fee = fields.Float(
        string='Biaya Konsultasi (Rp)',
        default=0.0,
        help='Digunakan modul billing untuk generate tagihan otomatis',
    )

    # ── ETA Engine ───────────────────────────────────────────
    avg_consult_time = fields.Integer(
        string='Rata-rata Waktu Periksa (menit)',
        default=15,
        help='Digunakan engine kalkulasi ETA antrean',
    )

    # ── Jadwal praktik ───────────────────────────────────────
    active_today = fields.Boolean(
        string='Praktik Hari Ini',
        default=False,
        help='Di-toggle oleh asisten setiap pagi. Reset otomatis tengah malam.',
    )
    practice_days = fields.Many2many(
        'clinic.practice.day',
        string='Hari Praktik',
    )

    # ── Stats ─────────────────────────────────────────────────
    today_queue_count = fields.Integer(
        string='Antrean Hari Ini',
        compute='_compute_today_queue',
    )

    def _compute_today_queue(self):
        from odoo import fields as F
        today = F.Date.today()
        Appt = self.env['clinic.appointment']
        for rec in self:
            rec.today_queue_count = Appt.search_count([
                ('doctor_id', '=', rec.id),
                ('appointment_date', '=', today),
                ('state', 'in', ['waiting', 'in_progress']),
            ])


class ClinicPracticeDay(models.Model):
    """Reference model untuk hari praktik dokter."""
    _name = 'clinic.practice.day'
    _description = 'Hari Praktik Dokter'

    name = fields.Char(required=True)
    day_of_week = fields.Integer(
        help='0=Senin, 1=Selasa, ..., 6=Minggu',
    )
