import re
import logging
from odoo import models, fields, api
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    _inherit = 'res.company'

    # ── Identitas Klinik ─────────────────────────────────────
    clinic_tagline = fields.Char(string='Tagline Klinik')
    clinic_address_detail = fields.Text(string='Alamat Lengkap')

    # ── Subdomain (prod) ──────────────────────────────────────
    clinic_subdomain = fields.Char(
        string='Subdomain',
        index=True,
        help='Contoh: rsudkota → rsudkota.klinikku.com (prod only)',
    )

    _sql_constraints = [
        ('unique_clinic_subdomain',
         'UNIQUE(clinic_subdomain)',
         'Subdomain ini sudah dipakai klinik lain.'),
    ]

    @api.constrains('clinic_subdomain')
    def _check_subdomain_format(self):
        pattern = re.compile(r'^[a-z0-9][a-z0-9\-]{1,30}[a-z0-9]$')
        for rec in self:
            if rec.clinic_subdomain and not pattern.match(rec.clinic_subdomain):
                raise ValidationError(
                    f'Subdomain tidak valid: "{rec.clinic_subdomain}". '
                    'Hanya huruf kecil, angka, tanda hubung. Min 3, max 32 karakter.'
                )

    # ── Jam Operasional ──────────────────────────────────────
    clinic_open_time = fields.Float(string='Jam Buka', default=8.0)
    clinic_close_time = fields.Float(string='Jam Tutup', default=20.0)

    # ── WA Config ────────────────────────────────────────────
    wa_gateway_url = fields.Char(
        string='WA Gateway URL',
        default='http://clinic_wa_gateway:3000',
    )
    wa_session_status = fields.Selection([
        ('connected',    'Terhubung'),
        ('disconnected', 'Terputus'),
        ('not_init',     'Belum Setup'),
    ], default='not_init', readonly=True)

    # ── Web Push ─────────────────────────────────────────────
    push_enabled = fields.Boolean(default=True)

    # ── ETA Buffer ───────────────────────────────────────────
    clinic_eta_buffer_minutes = fields.Integer(default=5)

    # ════════════════════════════════════════════════════════════
    # COMPANY RESOLUTION — dev dan prod dalam satu method
    # ════════════════════════════════════════════════════════════

    @api.model
    def _resolve_company_from_request(self, http_request):
        """
        Entry point tunggal untuk resolve company dari HTTP request.
        Dipanggil controller — tidak perlu tahu dev atau prod.

        Priority:
          1. Header X-Clinic-Subdomain (di-set nginx dari subdomain, prod)
          2. Query param ?company_id=X (dev fallback)
          3. Request session company (Odoo default)

        Return: res.company record atau False
        """
        app_env = self.env['ir.config_parameter'].sudo().get_param(
            'clinic.app_env', 'dev'
        )

        # ── PROD: resolve dari header X-Clinic-Subdomain ─────
        if app_env == 'prod':
            subdomain = (
                http_request.headers.get('X-Clinic-Subdomain', '') or ''
            ).strip().lower()

            if subdomain:
                company = self.sudo().search(
                    [('clinic_subdomain', '=', subdomain)], limit=1
                )
                if company:
                    _logger.debug(
                        'PROD: resolved company "%s" dari subdomain "%s"',
                        company.name, subdomain
                    )
                    return company
                else:
                    _logger.warning('PROD: subdomain "%s" tidak dikenali', subdomain)
                    return False

            # Root domain (klinikku.com tanpa subdomain) → main company
            return self.env.ref('base.main_company', raise_if_not_found=False)

        # ── DEV: resolve dari query param ?company_id=X ───────
        company_id_param = http_request.params.get('company_id') or \
                           http_request.args.get('company_id')

        if company_id_param:
            try:
                company = self.sudo().browse(int(company_id_param))
                if company.exists():
                    _logger.debug(
                        'DEV: resolved company "%s" dari ?company_id=%s',
                        company.name, company_id_param
                    )
                    return company
            except (ValueError, TypeError):
                pass

        # Default: company dari session Odoo
        return False
