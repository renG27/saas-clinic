import logging
import requests as req_lib
from odoo import models, fields, api
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Mapping field name → ir.config_parameter key
PARAM_MAP = {
    'app_env':              'clinic.app_env',
    'base_domain':          'clinic.base_domain',
    'vapid_public_key':     'clinic.vapid_public_key',
    'vapid_private_key':    'clinic.vapid_private_key',
    'vapid_claims_email':   'clinic.vapid_claims_email',
    'wa_gateway_url':       'clinic.wa_gateway_url',
    'wa_gateway_api_secret':'clinic.wa_gateway_api_secret',
    'wa_webhook_secret':    'clinic.wa_webhook_secret',
    'qris_api_url':         'clinic.qris_api_url',
    'qris_api_key':         'clinic.qris_api_key',
    'qris_merchant_id':     'clinic.qris_merchant_id',
    'qris_webhook_secret':  'clinic.qris_webhook_secret',
    'redis_url':            'clinic.redis_url',
}


class ClinicSystemConfig(models.TransientModel):
    """
    Wizard UI untuk mengelola semua ir.config_parameter klinik SaaS.
    Menggantikan kebutuhan masuk ke Technical → Parameters.
    Hanya accessible oleh group_system (Odoo Administrator).
    """
    _name = 'clinic.system.config'
    _description = 'Clinic SaaS System Configuration'

    # ── Environment ───────────────────────────────────────────
    app_env = fields.Selection([
        ('dev',  'Development (localhost, no SSL, ?company_id=X)'),
        ('prod', 'Production (domain + subdomain + SSL)'),
    ], string='App Environment', required=True, default='dev')

    base_domain = fields.Char(
        string='Base Domain',
        placeholder='klinikku.com',
        help='Domain utama tanpa www. Hanya diisi saat mode Production.',
    )

    # ── VAPID Web Push ────────────────────────────────────────
    vapid_public_key = fields.Char(
        string='VAPID Public Key',
        help='Generate via: npx web-push generate-vapid-keys',
    )
    vapid_private_key = fields.Char(
        string='VAPID Private Key',
        help='Jangan pernah share private key ini.',
    )
    vapid_claims_email = fields.Char(
        string='VAPID Claims Email',
        placeholder='admin@klinikku.com',
    )

    # ── WA Gateway ───────────────────────────────────────────
    wa_gateway_url = fields.Char(
        string='WA Gateway URL',
        default='http://clinic_wa_gateway:3000',
    )
    wa_gateway_api_secret = fields.Char(
        string='WA Gateway API Secret',
        help='Bearer token untuk Odoo → wa-gateway',
    )
    wa_webhook_secret = fields.Char(
        string='WA Webhook HMAC Secret',
        help='Untuk verifikasi callback dari wa-gateway ke Odoo',
    )

    # ── QRIS ─────────────────────────────────────────────────
    qris_api_url = fields.Char(string='QRIS API URL')
    qris_api_key = fields.Char(string='QRIS API Key')
    qris_merchant_id = fields.Char(string='QRIS Merchant ID')
    qris_webhook_secret = fields.Char(string='QRIS Webhook Secret')

    # ── Redis ─────────────────────────────────────────────────
    redis_url = fields.Char(
        string='Redis URL',
        placeholder='redis://:password@clinic_redis:6379',
        help='Kosongkan jika tidak pakai Redis (WA queue akan proses via cron DB)',
    )

    # ═══════════════════════════════════════════════════════════
    # Lifecycle: load dari ir.config_parameter saat wizard dibuka
    # ═══════════════════════════════════════════════════════════

    @api.model
    def default_get(self, fields_list):
        """Isi default value dari ir.config_parameter yang sudah tersimpan."""
        res = super().default_get(fields_list)
        params = self.env['ir.config_parameter'].sudo()
        for field_name, param_key in PARAM_MAP.items():
            if field_name in fields_list:
                val = params.get_param(param_key, '')
                if val:
                    res[field_name] = val
        return res

    # ═══════════════════════════════════════════════════════════
    # Actions
    # ═══════════════════════════════════════════════════════════

    def action_save(self):
        """Simpan semua field ke ir.config_parameter."""
        params = self.env['ir.config_parameter'].sudo()

        for field_name, param_key in PARAM_MAP.items():
            value = getattr(self, field_name, '') or ''
            params.set_param(param_key, value)

        # Sync APP_ENV dan BASE_DOMAIN ke web.base.url jika prod
        if self.app_env == 'prod' and self.base_domain:
            params.set_param('web.base.url', f'https://{self.base_domain}')

        _logger.info('Clinic system config saved by user %s', self.env.user.login)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Konfigurasi Tersimpan',
                'message': 'Semua setting berhasil disimpan ke database.',
                'type': 'success',
                'sticky': False,
            },
        }

    def action_test_wa(self):
        """Test koneksi ke wa-gateway."""
        url = self.wa_gateway_url or 'http://clinic_wa_gateway:3000'
        secret = self.wa_gateway_api_secret or ''

        try:
            resp = req_lib.get(
                f"{url.rstrip('/')}/health",
                headers={'Authorization': f'Bearer {secret}'},
                timeout=5,
            )
            data = resp.json()
            msg = f"✓ WA Gateway OK — {data.get('active_sessions', 0)} sesi aktif"
            notif_type = 'success'
        except Exception as e:
            msg = f"✗ Gagal koneksi ke {url}: {e}"
            notif_type = 'danger'

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Test WA Gateway',
                'message': msg,
                'type': notif_type,
                'sticky': True,
            },
        }

    def action_test_push(self):
        """Test Web Push — kirim notifikasi ke diri sendiri."""
        partner = self.env.user.partner_id
        subs = self.env['clinic.push.subscription'].search([
            ('partner_id', '=', partner.id),
        ], limit=1)

        if not subs:
            raise UserError(
                'Tidak ada Web Push subscription untuk user ini. '
                'Buka halaman portal klinik dulu dan allow notifikasi.'
            )

        subs._send_push({
            'title': 'Test Web Push ✓',
            'body': 'Konfigurasi VAPID berhasil! Notifikasi berfungsi.',
            'type': 'info',
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Test Push Terkirim',
                'message': 'Cek notifikasi di device kamu.',
                'type': 'success',
                'sticky': False,
            },
        }

    def action_open_wa_setup(self):
        """Shortcut buka halaman WA Session setup di portal."""
        return {
            'type': 'ir.actions.act_url',
            'url': '/clinic/wa/session/qr',
            'target': 'new',
        }


# ═══════════════════════════════════════════════════════════════
# Extend res.company — tambah action buttons untuk WA session
# ═══════════════════════════════════════════════════════════════

class ResCompanyWaActions(models.Model):
    _inherit = 'res.company'

    def action_open_wa_setup(self):
        """Buka halaman QR/pairing untuk company ini di tab baru."""
        return {
            'type': 'ir.actions.act_url',
            'url': f'/clinic/wa/session/qr?company_id={self.id}',
            'target': 'new',
        }

    def action_check_wa_status(self):
        """Refresh status WA session dari wa-gateway."""
        params = self.env['ir.config_parameter'].sudo()
        gateway_url = self.wa_gateway_url or params.get_param('clinic.wa_gateway_url', '')
        api_secret = params.get_param('clinic.wa_gateway_api_secret', '')

        if not gateway_url:
            raise UserError('WA Gateway URL belum dikonfigurasi di System Configuration.')

        try:
            resp = req_lib.get(
                f"{gateway_url.rstrip('/')}/status/{self.id}",
                headers={'Authorization': f'Bearer {api_secret}'},
                timeout=5,
            )
            data = resp.json()
            new_status = 'connected' if data.get('connected') else 'disconnected'
            self.wa_session_status = new_status

            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': f'Status WA — {self.name}',
                    'message': f'Status: {new_status}',
                    'type': 'success' if new_status == 'connected' else 'warning',
                    'sticky': False,
                },
            }
        except Exception as e:
            self.wa_session_status = 'disconnected'
            raise UserError(f'Gagal cek status WA Gateway: {e}')
