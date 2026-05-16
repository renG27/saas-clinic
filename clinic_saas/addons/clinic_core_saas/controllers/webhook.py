import hmac
import hashlib
import json
import logging

from odoo import http
from odoo.http import request, Response

_logger = logging.getLogger(__name__)


class ClinicWebhookController(http.Controller):

    # ════════════════════════════════════════════════════════════
    # WA DELIVERY STATUS CALLBACK — dari wa-gateway
    # ════════════════════════════════════════════════════════════

    @http.route('/webhook/wa/status', type='http', auth='public', csrf=False, methods=['POST'])
    def wa_status_callback(self, **kwargs):
        """
        Dipanggil oleh wa-gateway saat pesan berhasil terkirim atau gagal.
        Verifikasi HMAC-SHA256 sebelum proses.
        """
        body = request.httprequest.get_data()
        sig_header = request.httprequest.headers.get('X-Hub-Signature-256', '')

        if not self._verify_hmac(body, sig_header, 'clinic.wa_webhook_secret'):
            _logger.warning('WA status callback: invalid HMAC signature dari %s', request.httprequest.remote_addr)
            return Response(json.dumps({'error': 'invalid_signature'}),
                            status=401, mimetype='application/json')

        try:
            data = json.loads(body)
            job_id = data.get('job_id')
            status = data.get('status')
            error_log = data.get('error_log')

            if job_id and status:
                request.env['clinic.wa.queue'].sudo()._handle_status_callback(
                    int(job_id), status, error_log
                )

            return Response(json.dumps({'ok': True}), status=200, mimetype='application/json')

        except Exception as e:
            _logger.error('WA status callback error: %s', e)
            return Response(json.dumps({'error': 'processing_error'}),
                            status=500, mimetype='application/json')

    # ════════════════════════════════════════════════════════════
    # WA INBOUND MESSAGE CALLBACK — dari wa-gateway
    # ════════════════════════════════════════════════════════════

    @http.route('/webhook/wa/inbound', type='http', auth='public', csrf=False, methods=['POST'])
    def wa_inbound_callback(self, **kwargs):
        """
        Dipanggil wa-gateway saat ada pesan masuk dari pasien.
        Digunakan untuk update Trust Score (reply dari pasien).
        """
        body = request.httprequest.get_data()
        sig_header = request.httprequest.headers.get('X-Hub-Signature-256', '')

        if not self._verify_hmac(body, sig_header, 'clinic.wa_webhook_secret'):
            return Response(json.dumps({'error': 'invalid_signature'}),
                            status=401, mimetype='application/json')

        try:
            data = json.loads(body)
            clinic_id = data.get('clinic_id')
            from_number = data.get('from', '')
            text = (data.get('text', '') or '').strip().upper()

            # Handle konfirmasi kehadiran
            CONFIRM_KEYWORDS = {'OKE', 'OK', 'SIAP', 'YA', 'IYA', 'HADIR', 'KONFIRMASI'}
            if text in CONFIRM_KEYWORDS and from_number:
                # Cari appointment yang menunggu konfirmasi
                from odoo import fields
                today = fields.Date.today()
                appt = request.env['clinic.appointment'].sudo().search([
                    ('patient_id.wa_number', 'ilike', from_number[-9:]),  # match 9 digit terakhir
                    ('appointment_date', 'in', [today, fields.Date.add(today, days=1)]),
                    ('state', 'in', ['draft', 'waiting']),
                    ('company_id', '=', int(clinic_id)) if clinic_id else ('id', '!=', 0),
                ], limit=1)

                if appt:
                    _logger.info('Konfirmasi kehadiran dari %s untuk appointment %s', from_number, appt.name)
                    appt.sudo().message_post(
                        body=f'Pasien konfirmasi kehadiran via WhatsApp: "{text}"'
                    )

            return Response(json.dumps({'ok': True}), status=200, mimetype='application/json')

        except Exception as e:
            _logger.error('WA inbound callback error: %s', e)
            return Response(json.dumps({'error': 'processing_error'}),
                            status=500, mimetype='application/json')

    # ════════════════════════════════════════════════════════════
    # UTILITIES
    # ════════════════════════════════════════════════════════════

    def _verify_hmac(self, body: bytes, sig_header: str, param_key: str) -> bool:
        """
        Verifikasi HMAC-SHA256 signature.
        sig_header format: 'sha256=<hex_digest>'
        """
        params = request.env['ir.config_parameter'].sudo()
        secret = params.get_param(param_key, '')

        if not secret:
            _logger.warning('HMAC secret belum dikonfigurasi untuk %s', param_key)
            return False

        expected = 'sha256=' + hmac.new(
            secret.encode('utf-8'),
            body,
            hashlib.sha256,
        ).hexdigest()

        # Constant-time comparison untuk mencegah timing attack
        return hmac.compare_digest(sig_header, expected)
