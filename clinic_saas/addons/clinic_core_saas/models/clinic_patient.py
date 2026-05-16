from odoo import models, fields, api


class ClinicPatient(models.Model):
    _inherit = 'res.partner'

    # ── Patient flag ─────────────────────────────────────────
    is_patient = fields.Boolean(
        string='Adalah Pasien',
        default=False,
        index=True,
    )

    # ── Family relation ──────────────────────────────────────
    # JANGAN gunakan parent_id — sudah dipakai Odoo untuk Company/Contact
    family_account_id = fields.Many2one(
        'res.partner',
        string='Kepala Keluarga',
        domain=[('is_patient', '=', True)],
        ondelete='set null',
        index=True,
        help='Akun utama keluarga (misal: akun Ibu yang mendaftarkan Anak)',
    )
    family_member_ids = fields.One2many(
        'res.partner',
        'family_account_id',
        string='Anggota Keluarga',
    )

    # ── Data medis dasar ─────────────────────────────────────
    dob = fields.Date(string='Tanggal Lahir')
    age = fields.Integer(
        string='Usia',
        compute='_compute_age',
        store=False,
    )
    gender = fields.Selection([
        ('male',   'Laki-laki'),
        ('female', 'Perempuan'),
    ], string='Jenis Kelamin')
    blood_type = fields.Selection([
        ('A+', 'A+'), ('A-', 'A-'),
        ('B+', 'B+'), ('B-', 'B-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'),
        ('O+', 'O+'), ('O-', 'O-'),
    ], string='Golongan Darah')
    allergy_notes = fields.Text(string='Catatan Alergi')

    # ── Kontak WA ────────────────────────────────────────────
    wa_number = fields.Char(
        string='Nomor WhatsApp',
        help='Format internasional tanpa +: 628xxx',
    )

    # ── Portal access ─────────────────────────────────────────
    portal_active = fields.Boolean(
        string='Akses Portal Aktif',
        default=False,
    )

    # ── Stats (compute, tidak stored) ────────────────────────
    appointment_count = fields.Integer(
        string='Jumlah Kunjungan',
        compute='_compute_appointment_count',
    )
    last_visit_date = fields.Date(
        string='Kunjungan Terakhir',
        compute='_compute_last_visit',
    )

    # ── Compute methods ───────────────────────────────────────
    @api.depends('dob')
    def _compute_age(self):
        from datetime import date
        today = date.today()
        for rec in self:
            if rec.dob:
                delta = today - rec.dob
                rec.age = delta.days // 365
            else:
                rec.age = 0

    def _compute_appointment_count(self):
        Appt = self.env['clinic.appointment']
        for rec in self:
            rec.appointment_count = Appt.search_count([
                ('patient_id', '=', rec.id),
                ('state', 'not in', ['cancel']),
            ])

    def _compute_last_visit(self):
        Appt = self.env['clinic.appointment']
        for rec in self:
            last = Appt.search([
                ('patient_id', '=', rec.id),
                ('state', '=', 'done'),
            ], order='appointment_date desc', limit=1)
            rec.last_visit_date = last.appointment_date if last else False
