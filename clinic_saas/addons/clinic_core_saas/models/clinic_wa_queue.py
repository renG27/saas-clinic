import json
import logging
from odoo import models, fields, api

_logger = logging.getLogger(__name__)

MAX_RETRY = 3


class ClinicWaQueue(models.Model):
    _name = 'clinic.wa.queue'
    _description = 'WA Outbound Queue'
    _order = 'scheduled_at asc'

    company_id = fields.Many2one(
        'res.company', required=True, index=True,
        default=lambda self: self.env.company,
    )
    appointment_id = fields.Many2one(
        'clinic.appointment', ondelete='cascade', index=True,
    )
    wa_number = fields.Char(string='Nomor WA', required=True)
    payload_text = fields.Text(string='Teks Pesan', required=True)
    scheduled_at = fields.Datetime(string='Jadwal Kirim', required=True, index=True)

    status = fields.Selection([
        ('pending', 'Pending'),
        ('sent',    'Terkirim'),
        ('failed',  'Gagal'),
    ], default='pending', index=True)

    retry_count = fields.Integer(default=0)
    sent_at = fields.Datetime(readonly=True)
    error_log = fields.Text(readonly=True)

    # ── Redis enqueue saat record dibuat ─────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Enqueue ke Redis secara non-blocking
        # Jika Redis tidak tersedia, cron akan process dari PostgreSQL
        for rec in records:
            rec._enqueue_to_redis()
        return records

    def _enqueue_to_redis(self):
        """Push job ke Redis LPUSH wa:outbound."""
        try:
            redis_client = self._get_redis_client()
            if not redis_client:
                return  # Fallback ke cron PostgreSQL

            job = {
                'id': self.id,
                'clinic_id': self.company_id.id,
                'wa_number': self.wa_number,
                'payload_text': self.payload_text,
                'retry_count': self.retry_count,
            }
            redis_client.lpush('wa:outbound', json.dumps(job))
            _logger.debug('Job %d enqueued ke Redis', self.id)

        except Exception as e:
            _logger.warning('Gagal enqueue ke Redis: %s — akan diproses via cron PostgreSQL', e)

    def _get_redis_client(self):
        """Lazy get Redis client dari config parameter."""
        try:
            import redis as redis_lib
            params = self.env['ir.config_parameter'].sudo()
            redis_url = params.get_param('clinic.redis_url')
            if not redis_url:
                return None
            # Singleton-ish: simpan di environment context
            if not hasattr(self.env, '_clinic_redis'):
                client = redis_lib.from_url(redis_url, decode_responses=True, socket_timeout=2)
                client.ping()  # test connection
                # Tidak bisa simpan di env (immutable), pakai module-level cache
            return redis_lib.from_url(redis_url, decode_responses=True, socket_timeout=2)
        except Exception:
            return None

    # ── Cron: Process pending dari PostgreSQL ─────────────────
    @api.model
    def _process_queue(self):
        """
        Cron setiap 5 menit.
        Fallback processor jika Redis tidak tersedia atau job tidak ter-enqueue.
        """
        now = fields.Datetime.now()
        pending = self.search([
            ('status', '=', 'pending'),
            ('scheduled_at', '<=', now),
            ('retry_count', '<', MAX_RETRY),
        ], limit=50)  # Proses max 50 per cycle

        _logger.info('Processing %d pending WA jobs dari PostgreSQL', len(pending))

        for record in pending:
            record._send_via_gateway()

    def _send_via_gateway(self):
        """Hit wa-gateway REST API."""
        import requests as req_lib
        params = self.env['ir.config_parameter'].sudo()
        gateway_url = (
            self.company_id.wa_gateway_url
            or params.get_param('clinic.wa_gateway_url', 'http://clinic_wa_gateway:3000')
        )
        api_secret = params.get_param('clinic.wa_gateway_api_secret', '')

        try:
            resp = req_lib.post(
                f"{gateway_url.rstrip('/')}/send",
                json={
                    'clinic_id': self.company_id.id,
                    'wa_number': self.wa_number,
                    'message': self.payload_text,
                },
                headers={'Authorization': f'Bearer {api_secret}'},
                timeout=15,
            )
            resp.raise_for_status()
            self.write({
                'status': 'sent',
                'sent_at': fields.Datetime.now(),
                'error_log': False,
            })
            _logger.info('WA queue %d terkirim ke %s', self.id, self.wa_number)

        except Exception as e:
            new_retry = self.retry_count + 1
            new_status = 'failed' if new_retry >= MAX_RETRY else 'pending'
            self.write({
                'retry_count': new_retry,
                'error_log': str(e)[:500],
                'status': new_status,
            })
            _logger.error('WA queue %d gagal (retry %d/%d): %s', self.id, new_retry, MAX_RETRY, e)

    # ── Webhook callback dari wa-gateway ─────────────────────
    @api.model
    def _handle_status_callback(self, job_id, status, error_log=None):
        """Dipanggil dari controller /webhook/wa/status."""
        record = self.browse(job_id)
        if not record.exists():
            return False
        vals = {'status': status}
        if status == 'sent':
            vals['sent_at'] = fields.Datetime.now()
        if error_log:
            vals['error_log'] = error_log[:500]
        record.write(vals)
        return True
