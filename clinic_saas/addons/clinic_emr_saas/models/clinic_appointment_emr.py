import base64
import logging
from odoo import models, fields, api
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# Validasi attachment
ALLOWED_MIME_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'application/pdf'}
MAX_FILE_SIZE_MB = 5
MAX_FILES_PER_APPT = 10


class ClinicAppointmentEMR(models.Model):
    """
    Extend clinic.appointment dengan SOAP fields dan attachment foto resep.
    Install clinic_emr_saas untuk mengaktifkan.
    """
    _inherit = 'clinic.appointment'

    # ── SOAP Fields ───────────────────────────────────────────
    # S — Subjective: keluhan pasien (apa yang dirasakan)
    medical_subjective = fields.Text(
        string='S — Keluhan Pasien',
        help='Apa yang dirasakan pasien, dalam kata-kata pasien sendiri.',
    )
    # O — Objective: hasil pemeriksaan fisik, tanda vital
    medical_objective = fields.Text(
        string='O — Pemeriksaan Fisik',
        help='Temuan objektif: TD, HR, RR, suhu, saturasi, pemeriksaan fisik.',
    )
    # A — Assessment: diagnosis
    medical_assessment = fields.Text(
        string='A — Diagnosis / Penilaian',
        help='Diagnosis atau penilaian klinis dokter.',
    )
    # P — Plan: tindakan dan resep
    medical_plan = fields.Text(
        string='P — Tindakan & Resep',
        help='Rencana tindakan, resep obat, rujukan, jadwal kontrol.',
    )

    # ── Tanda Vital (opsional, sering diisi perawat sebelum dokter) ──
    vital_bp_systolic  = fields.Integer(string='TD Sistolik (mmHg)')
    vital_bp_diastolic = fields.Integer(string='TD Diastolik (mmHg)')
    vital_heart_rate   = fields.Integer(string='Nadi (bpm)')
    vital_temperature  = fields.Float(string='Suhu (°C)', digits=(4, 1))
    vital_spo2         = fields.Integer(string='SpO2 (%)')
    vital_weight       = fields.Float(string='BB (kg)', digits=(5, 1))
    vital_height       = fields.Float(string='TB (cm)', digits=(5, 1))

    # ── BMI auto-compute ─────────────────────────────────────
    vital_bmi = fields.Float(
        string='BMI',
        compute='_compute_bmi',
        digits=(4, 1),
        store=True,
    )

    # ── Attachment: foto resep / tindakan ─────────────────────
    # Menggunakan ir.attachment bawaan Odoo — TIDAK perlu model baru
    medical_attachment_ids = fields.Many2many(
        'ir.attachment',
        'clinic_appt_attachment_rel',
        'appointment_id',
        'attachment_id',
        string='Foto Resep / Tindakan',
    )
    medical_attachment_count = fields.Integer(
        compute='_compute_attachment_count',
        string='Jumlah Lampiran',
    )

    # ── EMR completion flag ───────────────────────────────────
    emr_completed = fields.Boolean(
        string='EMR Lengkap',
        default=False,
        help='Di-set True saat dokter selesai mengisi SOAP.',
    )

    # ── Compute methods ───────────────────────────────────────
    @api.depends('vital_weight', 'vital_height')
    def _compute_bmi(self):
        for rec in self:
            if rec.vital_weight and rec.vital_height and rec.vital_height > 0:
                height_m = rec.vital_height / 100
                rec.vital_bmi = rec.vital_weight / (height_m ** 2)
            else:
                rec.vital_bmi = 0.0

    def _compute_attachment_count(self):
        for rec in self:
            rec.medical_attachment_count = len(rec.medical_attachment_ids)

    # ── Override action_done untuk set emr_completed ─────────
    def action_done(self):
        for rec in self:
            if rec.medical_assessment or rec.medical_plan:
                rec.emr_completed = True
        return super().action_done()


class ClinicAttachmentValidator(models.Model):
    """
    Extend ir.attachment untuk validasi upload via controller EMR.
    Validasi dilakukan di controller, bukan di model,
    agar tidak mempengaruhi attachment Odoo lain.
    """
    _inherit = 'ir.attachment'

    @api.model
    def validate_clinic_attachment(self, mimetype: str, size_bytes: int):
        """
        Panggil dari controller sebelum create attachment.
        Raise ValidationError jika tidak valid.
        """
        if mimetype not in ALLOWED_MIME_TYPES:
            raise ValidationError(
                f'Format file tidak didukung: {mimetype}. '
                f'Gunakan: JPEG, PNG, WebP, atau PDF.'
            )
        max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
        if size_bytes > max_bytes:
            raise ValidationError(
                f'Ukuran file melebihi batas {MAX_FILE_SIZE_MB}MB.'
            )
