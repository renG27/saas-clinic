import json
import hmac
import hashlib
import logging
from odoo import http, fields
from odoo.http import request, Response

_logger = logging.getLogger(__name__)


class ClinicQrisWebhookController(http.Controller):

    @http.route('/webhook/qris/callback', type='http', auth='public', csrf=False, methods=['POST'])
    def qris_callback(self, **kwargs):
        """
        Callback dari QRIS payment gateway saat pembayaran berhasil.
        Idempotency: cek payment_reference sebelum update state.
        """
        body = request.httprequest.get_data()

        # Verifikasi signature gateway
        sig_header = request.httprequest.headers.get('X-Signature', '')
        params = request.env['ir.config_parameter'].sudo()
        webhook_secret = params.get_param('clinic.qris_webhook_secret', '')

        if webhook_secret:
            expected = hmac.new(
                webhook_secret.encode(), body, hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(sig_header, expected):
                _logger.warning('QRIS callback: invalid signature')
                return Response(json.dumps({'error': 'invalid_signature'}),
                                status=401, mimetype='application/json')

        try:
            data = json.loads(body)
            reference = data.get('reference') or data.get('merchant_ref')
            status = data.get('status', '').lower()

            if not reference:
                return Response(json.dumps({'error': 'missing_reference'}),
                                status=400, mimetype='application/json')

            # Idempotency: cari bill by payment_reference
            bill = request.env['clinic.bill'].sudo().search([
                ('payment_reference', '=', reference),
            ], limit=1)

            if not bill:
                _logger.warning('QRIS callback: bill tidak ditemukan untuk ref %s', reference)
                return Response(json.dumps({'error': 'bill_not_found'}),
                                status=404, mimetype='application/json')

            # Idempotency: jika sudah paid, return 200 tanpa proses ulang
            if bill.state == 'paid':
                _logger.info('QRIS callback: bill %s sudah paid, skip (idempotent)', bill.name)
                return Response(json.dumps({'ok': True, 'idempotent': True}),
                                status=200, mimetype='application/json')

            if status in ('success', 'paid', 'settlement', 'capture'):
                bill.write({
                    'state': 'paid',
                    'payment_method': 'qris',
                    'paid_at': fields.Datetime.now(),
                })
                _logger.info('QRIS payment berhasil untuk bill %s (ref: %s)', bill.name, reference)
            elif status in ('failed', 'expired', 'cancel'):
                _logger.info('QRIS payment gagal/expired untuk bill %s (ref: %s)', bill.name, reference)
                # Hapus QRIS data agar bisa generate ulang
                bill.write({'qris_code': False, 'qris_expiry': False})

            return Response(json.dumps({'ok': True}), status=200, mimetype='application/json')

        except Exception as e:
            _logger.error('QRIS callback error: %s', e)
            return Response(json.dumps({'error': 'processing_error'}),
                            status=500, mimetype='application/json')
