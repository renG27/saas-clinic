import json
import logging
from odoo import models, fields, api

_logger = logging.getLogger(__name__)


class ClinicPushSubscription(models.Model):
    _name = 'clinic.push.subscription'
    _description = 'Web Push VAPID Subscription'
    _order = 'create_date desc'

    partner_id = fields.Many2one(
        'res.partner',
        required=True,
        ondelete='cascade',
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )

    # Data subscription dari browser (dari PushSubscription.toJSON())
    endpoint = fields.Text(required=True)
    p256dh = fields.Text(required=True, string='Public Key (p256dh)')
    auth = fields.Text(required=True, string='Auth Secret')
    user_agent = fields.Char(string='User Agent')

    # Constraint: satu endpoint hanya bisa ada sekali
    _sql_constraints = [
        ('unique_endpoint', 'UNIQUE(endpoint)', 'Endpoint subscription sudah terdaftar.'),
    ]

    def _send_push(self, payload: dict):
        """
        Kirim Web Push ke subscription ini via pywebpush.
        payload: dict dengan keys: title, body, type, url, appointment_id (optional)
        """
        try:
            from pywebpush import webpush, WebPushException
        except ImportError:
            _logger.error('pywebpush tidak ter-install. Jalankan: pip install pywebpush')
            return

        params = self.env['ir.config_parameter'].sudo()
        private_key = params.get_param('clinic.vapid_private_key')
        claims_email = params.get_param('clinic.vapid_claims_email', 'admin@clinic.local')

        if not private_key:
            _logger.warning('VAPID private key belum dikonfigurasi, skip Web Push')
            return

        try:
            webpush(
                subscription_info={
                    'endpoint': self.endpoint,
                    'keys': {'p256dh': self.p256dh, 'auth': self.auth},
                },
                data=json.dumps(payload),
                vapid_private_key=private_key,
                vapid_claims={'sub': f'mailto:{claims_email}'},
            )
            _logger.debug('Web Push terkirim ke partner %s', self.partner_id.id)

        except Exception as e:
            err_str = str(e)
            _logger.error('Web Push gagal untuk subscription %s: %s', self.id, err_str)

            # Jika subscription expired (HTTP 410), hapus otomatis
            if '410' in err_str or 'Gone' in err_str:
                _logger.info('Subscription %s expired, dihapus otomatis', self.id)
                self.unlink()

    # ── Upsert subscription dari browser ─────────────────────
    @api.model
    def register_subscription(self, partner_id, company_id, subscription_data, user_agent=''):
        """
        Dipanggil dari controller POST /api/v1/push/subscribe.
        subscription_data: dict dari browser PushSubscription.toJSON()
        """
        endpoint = subscription_data.get('endpoint')
        keys = subscription_data.get('keys', {})
        p256dh = keys.get('p256dh')
        auth = keys.get('auth')

        if not all([endpoint, p256dh, auth]):
            raise ValueError('Data subscription tidak lengkap')

        # Update jika endpoint sudah ada, buat baru jika belum
        existing = self.search([('endpoint', '=', endpoint)], limit=1)
        if existing:
            existing.write({
                'partner_id': partner_id,
                'company_id': company_id,
                'p256dh': p256dh,
                'auth': auth,
                'user_agent': user_agent,
            })
            return existing
        else:
            return self.create({
                'partner_id': partner_id,
                'company_id': company_id,
                'endpoint': endpoint,
                'p256dh': p256dh,
                'auth': auth,
                'user_agent': user_agent,
            })
