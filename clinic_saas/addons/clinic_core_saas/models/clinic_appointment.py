from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
from datetime import timedelta
import random
import logging

_logger = logging.getLogger(__name__)


class ClinicAppointment(models.Model):
    _name = 'clinic.appointment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Clinic Appointment'
    _order = 'queue_number asc, appointment_date asc'
    _rec_name = 'name'

    # ── Identitas ─────────────────────────────────────────────
    name = fields.Char(
        string='No. Appointment',
        readonly=True,
        copy=False,
        default='/',
    )
    company_id = fields.Many2one(
        'res.company',
        string='Klinik',
        required=True,
        default=lambda self: self.env.company,
        index=True,
        tracking=True,
    )

    # ── Relasi utama ─────────────────────────────────────────
    patient_id = fields.Many2one(
        'res.partner',
        string='Pasien',
        required=True,
        domain=[('is_patient', '=', True)],
        tracking=True,
        index=True,
    )
    doctor_id = fields.Many2one(
        'hr.employee',
        string='Dokter',
        required=True,
        domain=[('is_doctor', '=', True)],
        tracking=True,
        index=True,
    )

    # ── Jadwal ───────────────────────────────────────────────
    appointment_date = fields.Date(
        string='Tanggal',
        required=True,
        index=True,
        tracking=True,
    )
    appointment_slot = fields.Selection([
        ('pagi',  'Pagi (08.00–12.00)'),
        ('siang', 'Siang (12.00–16.00)'),
        ('sore',  'Sore (16.00–20.00)'),
    ], string='Sesi')

    # ── Antrean ──────────────────────────────────────────────
    queue_number = fields.Integer(
        string='No. Antrean',
        index=True,
        readonly=True,
        copy=False,
    )

    # ── State machine ─────────────────────────────────────────
    state = fields.Selection([
        ('draft',       'Draft'),
        ('waiting',     'Menunggu'),
        ('in_progress', 'Diperiksa'),
        ('done',        'Selesai'),
        ('no_show',     'Tidak Hadir'),
        ('cancel',      'Dibatalkan'),
    ], string='Status', default='draft', tracking=True, index=True)

    # ── Timestamp tracking (untuk ETA akurat) ─────────────────
    in_progress_since = fields.Datetime(
        string='Mulai Diperiksa',
        readonly=True,
        copy=False,
    )
    no_show_at = fields.Datetime(
        string='Waktu No-Show',
        readonly=True,
        copy=False,
    )
    done_at = fields.Datetime(
        string='Selesai Pada',
        readonly=True,
        copy=False,
    )

    # ── Tipe kunjungan ────────────────────────────────────────
    visit_type = fields.Selection([
        ('new',       'Kunjungan Baru'),
        ('control',   'Kontrol'),
        ('emergency', 'Darurat'),
    ], string='Tipe Kunjungan', default='new')

    # ── Notes ─────────────────────────────────────────────────
    notes = fields.Text(string='Catatan Pendaftaran')

    # ── WA tracking ──────────────────────────────────────────
    wa_h1_sent = fields.Boolean(string='WA H-1 Terkirim', default=False, copy=False)
    wa_hariH_sent = fields.Boolean(string='WA Hari-H Terkirim', default=False, copy=False)

    # ── Source ───────────────────────────────────────────────
    source = fields.Selection([
        ('online',  'Booking Online'),
        ('walkin',  'Walk-in'),
        ('phone',   'Telepon'),
    ], string='Sumber Booking', default='online')

    # ── Computed: patient info shortcuts ─────────────────────
    patient_wa = fields.Char(related='patient_id.wa_number', string='WA Pasien', readonly=True)
    doctor_avg_time = fields.Integer(
        related='doctor_id.avg_consult_time',
        string='Avg Waktu Dokter',
        readonly=True,
    )

    # ═══════════════════════════════════════════════════════════
    # ORM OVERRIDES
    # ═══════════════════════════════════════════════════════════

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.appointment') or '/'
            # Generate queue number jika langsung waiting (walk-in)
            if vals.get('state') == 'waiting' and not vals.get('queue_number'):
                vals['queue_number'] = self._get_next_queue_number(
                    vals['doctor_id'],
                    vals['appointment_date'],
                    vals.get('company_id', self.env.company.id),
                )
        return super().create(vals_list)

    # ═══════════════════════════════════════════════════════════
    # STATE MACHINE ACTIONS
    # ═══════════════════════════════════════════════════════════

    def action_confirm(self):
        """draft → waiting. Pasien check-in di klinik."""
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Hanya appointment draft yang bisa dikonfirmasi.'))
            queue_num = self._get_next_queue_number(
                rec.doctor_id.id,
                rec.appointment_date,
                rec.company_id.id,
            )
            rec.write({
                'state': 'waiting',
                'queue_number': queue_num,
            })
            _logger.info('Appointment %s confirmed, queue #%s', rec.name, queue_num)

    def action_call(self):
        """waiting → in_progress. Asisten klik [PANGGIL]."""
        for rec in self:
            if rec.state != 'waiting':
                raise UserError(_('Hanya pasien yang menunggu yang bisa dipanggil.'))
            rec.write({
                'state': 'in_progress',
                'in_progress_since': fields.Datetime.now(),
            })
            # Trigger notifikasi
            rec._trigger_push_notification()
            rec._queue_wa_message('panggilan')
            _logger.info('Appointment %s called, in_progress_since=%s', rec.name, rec.in_progress_since)

    def action_done(self):
        """in_progress → done. Asisten/Dokter klik [SELESAI]."""
        for rec in self:
            if rec.state != 'in_progress':
                raise UserError(_('Hanya appointment yang sedang berjalan yang bisa diselesaikan.'))
            rec.write({
                'state': 'done',
                'done_at': fields.Datetime.now(),
            })
            # Hook untuk add-on billing (jika ter-install)
            if hasattr(rec, '_generate_draft_bill'):
                rec._generate_draft_bill()
            # Jadwalkan WA follow-up kontrol berikutnya
            rec._queue_wa_message('done')
            _logger.info('Appointment %s done', rec.name)

    def action_no_show(self):
        """waiting → no_show. Pasien tidak datang."""
        for rec in self:
            if rec.state not in ('draft', 'waiting'):
                raise UserError(_('Status tidak valid untuk no-show.'))
            rec.write({
                'state': 'no_show',
                'no_show_at': fields.Datetime.now(),
            })

    def action_cancel(self):
        """Batalkan appointment."""
        for rec in self:
            if rec.state in ('done',):
                raise UserError(_('Appointment yang sudah selesai tidak bisa dibatalkan.'))
            rec.write({'state': 'cancel'})

    def action_reset_draft(self):
        """Kembalikan ke draft (untuk koreksi)."""
        for rec in self:
            if rec.state not in ('cancel', 'no_show'):
                raise UserError(_('Hanya cancel/no_show yang bisa dikembalikan ke draft.'))
            rec.write({'state': 'draft', 'queue_number': 0})

    # ═══════════════════════════════════════════════════════════
    # QUEUE NUMBER — thread-safe via ir.sequence
    # ═══════════════════════════════════════════════════════════

    def _get_next_queue_number(self, doctor_id, appointment_date, company_id):
        """
        Generate queue number unik per (dokter, tanggal, company).
        Menggunakan raw SQL dengan advisory lock untuk menghindari race condition.
        """
        self.env.cr.execute("""
            SELECT pg_advisory_xact_lock(hashtext(%s::text));
            SELECT COALESCE(MAX(queue_number), 0) + 1
            FROM clinic_appointment
            WHERE doctor_id = %s
              AND appointment_date = %s
              AND company_id = %s
              AND state != 'cancel'
        """, (
            f"{company_id}-{doctor_id}-{appointment_date}",
            doctor_id,
            appointment_date,
            company_id,
        ))
        # Ambil result dari SELECT kedua
        result = self.env.cr.fetchone()
        return result[0] if result else 1

    # ═══════════════════════════════════════════════════════════
    # ETA — dihitung di sini, dipanggil oleh controller JSON
    # ═══════════════════════════════════════════════════════════

    def get_eta_data(self):
        """
        Hitung ETA untuk appointment ini.
        Return dict, dipanggil dari controller /api/v1/queue/eta.
        TIDAK stored — selalu real-time.
        """
        from datetime import datetime
        now = datetime.utcnow()
        avg = self.doctor_id.avg_consult_time or 15
        buffer = self.company_id.clinic_eta_buffer_minutes or 0

        # Cari yang sedang diperiksa dokter yang sama, hari yang sama
        current = self.search([
            ('doctor_id', '=', self.doctor_id.id),
            ('company_id', '=', self.company_id.id),
            ('state', '=', 'in_progress'),
            ('appointment_date', '=', self.appointment_date),
        ], limit=1)

        # Sisa waktu untuk pasien yang sedang diperiksa
        remaining_current = 0.0
        if current and current.in_progress_since:
            elapsed = (now - current.in_progress_since.replace(tzinfo=None)).seconds / 60
            remaining_current = max(0.0, avg - elapsed)

        # Berapa orang di depan (tidak termasuk yang sedang diperiksa)
        current_q = current.queue_number if current else 0
        people_before = max(0, self.queue_number - current_q - 1)

        wait_minutes = remaining_current + (people_before * avg) + buffer
        eta_dt = now + timedelta(minutes=wait_minutes)

        return {
            'appointment_id': self.id,
            'queue_number': self.queue_number,
            'state': self.state,
            'people_before': people_before,
            'wait_minutes': round(wait_minutes),
            'eta_iso': eta_dt.isoformat(),
            'eta_display': f"{int(wait_minutes)} menit" if wait_minutes > 1 else "Sebentar lagi",
            'current_serving': current.queue_number if current else 0,
            'doctor_name': self.doctor_id.name,
        }

    # ═══════════════════════════════════════════════════════════
    # WA INTEGRATION
    # ═══════════════════════════════════════════════════════════

    def _queue_wa_message(self, trigger_type):
        """Buat record di clinic.wa.queue untuk dikirim oleh worker."""
        if not self.patient_id.wa_number:
            _logger.warning('Pasien %s tidak punya nomor WA, skip WA queue', self.patient_id.name)
            return

        template = self.env['clinic.wa.template'].search([
            ('company_id', '=', self.company_id.id),
            ('trigger_type', '=', trigger_type),
            ('active', '=', True),
        ], limit=1)

        if not template:
            _logger.warning('Tidak ada WA template untuk trigger=%s, company=%s', trigger_type, self.company_id.id)
            return

        delay_sec = random.randint(3, 10)
        self.env['clinic.wa.queue'].create({
            'company_id': self.company_id.id,
            'appointment_id': self.id,
            'wa_number': self.patient_id.wa_number,
            'payload_text': template._render_message(self),
            'scheduled_at': fields.Datetime.now() + timedelta(seconds=delay_sec),
            'status': 'pending',
        })

    # ═══════════════════════════════════════════════════════════
    # WEB PUSH
    # ═══════════════════════════════════════════════════════════

    def _trigger_push_notification(self):
        """Kirim Web Push ke semua subscription pasien ini."""
        if not self.company_id.push_enabled:
            return
        subscriptions = self.env['clinic.push.subscription'].search([
            ('partner_id', '=', self.patient_id.id),
        ])
        for sub in subscriptions:
            sub._send_push({
                'title': f'Giliran Anda! — {self.company_id.name}',
                'body': f'Dr. {self.doctor_id.name} siap memeriksa Anda. No. Antrean: {self.queue_number}',
                'type': 'call',
                'appointment_id': self.id,
                'url': '/patient/dashboard',
            })

    # ═══════════════════════════════════════════════════════════
    # CRON METHODS
    # ═══════════════════════════════════════════════════════════

    @api.model
    def _send_h1_reminders(self):
        """Cron: Kirim WA reminder H-1 untuk appointment besok."""
        tomorrow = fields.Date.today() + timedelta(days=1)
        appointments = self.search([
            ('appointment_date', '=', tomorrow),
            ('state', 'in', ['draft', 'waiting']),
            ('wa_h1_sent', '=', False),
        ])
        for appt in appointments:
            appt._queue_wa_message('h_minus_1')
            appt.wa_h1_sent = True
        _logger.info('H-1 reminders queued: %d appointments', len(appointments))

    @api.model
    def _send_hariH_messages(self):
        """Cron: Kirim WA hari-H untuk appointment hari ini."""
        today = fields.Date.today()
        appointments = self.search([
            ('appointment_date', '=', today),
            ('state', 'in', ['draft', 'waiting']),
            ('wa_hariH_sent', '=', False),
        ])
        for appt in appointments:
            appt._queue_wa_message('hari_h')
            appt.wa_hariH_sent = True
        _logger.info('Hari-H messages queued: %d appointments', len(appointments))

    @api.model
    def _auto_mark_no_show(self):
        """
        Cron: Auto mark no_show jika appointment masih 'waiting'
        lebih dari 30 menit setelah slot dimulai.
        """
        from datetime import datetime, time as dt_time
        now = datetime.utcnow()
        slot_start = {
            'pagi':  dt_time(1, 0),   # 08:00 WIB = 01:00 UTC
            'siang': dt_time(5, 0),   # 12:00 WIB = 05:00 UTC
            'sore':  dt_time(9, 0),   # 16:00 WIB = 09:00 UTC
        }
        today = fields.Date.today()
        waiting = self.search([
            ('appointment_date', '=', today),
            ('state', '=', 'waiting'),
        ])
        for appt in waiting:
            slot_key = appt.appointment_slot or 'pagi'
            slot_dt = datetime.combine(today, slot_start.get(slot_key, dt_time(1, 0)))
            if (now - slot_dt).seconds > 30 * 60:  # > 30 menit
                appt.action_no_show()
                _logger.info('Auto no-show: %s', appt.name)
