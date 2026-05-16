import re
import random
import logging
from odoo import models, fields

_logger = logging.getLogger(__name__)


class ClinicWaTemplate(models.Model):
    _name = 'clinic.wa.template'
    _description = 'WA Message Template'
    _order = 'trigger_type, name'

    name = fields.Char(string='Nama Template', required=True)
    company_id = fields.Many2one(
        'res.company', string='Klinik',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    active = fields.Boolean(default=True)
    trigger_type = fields.Selection([
        ('h_minus_1', 'Reminder H-1'),
        ('hari_h',    'Reminder Hari-H'),
        ('panggilan', 'Panggilan Dokter'),
        ('done',      'Selesai Periksa'),
        ('no_show',   'Follow-up No Show'),
    ], string='Trigger', required=True)

    body_text = fields.Text(
        string='Teks Pesan',
        required=True,
        help=(
            'Gunakan spintax: {Halo|Hai|Selamat pagi} untuk variasi acak.\n'
            'Placeholder yang tersedia:\n'
            '  [Nama Pasien] — nama pasien\n'
            '  [No Antrean]  — nomor antrean\n'
            '  [Nama Dokter] — nama dokter\n'
            '  [Tanggal]     — tanggal appointment\n'
            '  [Sesi]        — slot pagi/siang/sore\n'
            '  [Nama Klinik] — nama klinik\n'
        ),
    )

    # ── Whitelist placeholder resolvers ──────────────────────
    # TIDAK ada eval/exec — hanya whitelist fungsi ini
    _PLACEHOLDERS = {
        '[Nama Pasien]': lambda r: r.patient_id.name or '',
        '[No Antrean]':  lambda r: str(r.queue_number) if r.queue_number else '-',
        '[Nama Dokter]': lambda r: r.doctor_id.name or '',
        '[Tanggal]':     lambda r: (
            r.appointment_date.strftime('%A, %d %B %Y')
            if r.appointment_date else ''
        ),
        '[Sesi]':        lambda r: dict(r._fields['appointment_slot'].selection).get(
            r.appointment_slot, ''
        ),
        '[Nama Klinik]': lambda r: r.company_id.name or '',
    }

    def _render_message(self, appointment_record):
        """
        Render template dengan spintax dan placeholder.
        appointment_record: clinic.appointment record
        """
        text = self.body_text or ''

        # 1. Resolve spintax {opsi1|opsi2|opsi3} → pilih acak
        def pick_random(match):
            choices = [c.strip() for c in match.group(1).split('|')]
            return random.choice(choices) if choices else ''

        text = re.sub(r'\{([^{}]+)\}', pick_random, text)

        # 2. Resolve placeholder (whitelist only)
        for placeholder, resolver in self._PLACEHOLDERS.items():
            if placeholder in text:
                try:
                    value = resolver(appointment_record)
                    text = text.replace(placeholder, str(value))
                except Exception as e:
                    _logger.warning('Gagal resolve placeholder %s: %s', placeholder, e)
                    text = text.replace(placeholder, '')

        return text.strip()
