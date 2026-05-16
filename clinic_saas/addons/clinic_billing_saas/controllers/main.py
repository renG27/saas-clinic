import json
import logging
from odoo import http, fields
from odoo.http import request

_logger = logging.getLogger(__name__)


class ClinicCashierController(http.Controller):

    @http.route('/cashier/pos', type='http', auth='user', website=True)
    def cashier_pos(self, **kwargs):
        if not request.env.user.has_group('clinic_core_saas.clinic_group_cashier'):
            return request.redirect('/web')

        today = fields.Date.today()
        # Tagihan draft hari ini
        draft_bills = request.env['clinic.bill'].search([
            ('state', '=', 'draft'),
            ('company_id', 'in', request.env.user.company_ids.ids),
        ], order='create_date desc')

        # Tagihan lunas hari ini
        paid_today = request.env['clinic.bill'].search([
            ('state', '=', 'paid'),
            ('paid_at', '>=', f'{today} 00:00:00'),
            ('company_id', 'in', request.env.user.company_ids.ids),
        ])

        total_today = sum(paid_today.mapped('total_amount'))

        initial_state = {
            'csrf_token': request.csrf_token(),
            'paid_count': len(paid_today),
            'total_today': total_today,
        }

        return request.render('clinic_billing_saas.cashier_pos_template', {
            'draft_bills': draft_bills,
            'paid_today': paid_today,
            'total_today_display': f"Rp {total_today:,.0f}".replace(',', '.'),
            'initial_state_json': json.dumps(initial_state),
        })

    @http.route('/cashier/bill/pay', type='json', auth='user')
    def pay_bill(self, bill_id, method='cash', **kwargs):
        if not request.env.user.has_group('clinic_core_saas.clinic_group_cashier'):
            return {'error': 'unauthorized'}

        bill = request.env['clinic.bill'].browse(int(bill_id))
        if not bill.exists():
            return {'error': 'not_found'}

        try:
            if method == 'cash':
                bill.action_pay_cash()
                return {'success': True, 'state': bill.state}
            elif method == 'qris':
                bill.action_generate_qris()
                return {
                    'success': True,
                    'qris_code': bill.qris_code,
                    'qris_expiry': str(bill.qris_expiry) if bill.qris_expiry else None,
                    'payment_reference': bill.payment_reference,
                }
            else:
                return {'error': f'Metode tidak dikenal: {method}'}
        except Exception as e:
            return {'error': str(e)}

    @http.route('/cashier/bill/add_line', type='json', auth='user')
    def add_bill_line(self, bill_id, description, qty, price_unit,
                      line_type='other', medicine_id=None, **kwargs):
        """Kasir tambah item ke tagihan (obat / tindakan tambahan)."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_cashier'):
            return {'error': 'unauthorized'}

        bill = request.env['clinic.bill'].browse(int(bill_id))
        if not bill.exists() or bill.state != 'draft':
            return {'error': 'not_found_or_not_draft'}

        vals = {
            'bill_id': bill.id,
            'description': description,
            'qty': float(qty),
            'price_unit': float(price_unit),
            'line_type': line_type,
        }
        if medicine_id:
            vals['medicine_id'] = int(medicine_id)

        line = request.env['clinic.bill.line'].create(vals)
        return {'success': True, 'line_id': line.id, 'subtotal': line.subtotal, 'total': bill.total_amount}

    @http.route('/cashier/bill/get', type='json', auth='user')
    def get_bill(self, bill_id, **kwargs):
        """Ambil detail tagihan untuk ditampilkan di POS."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_cashier'):
            return {'error': 'unauthorized'}
        bill = request.env['clinic.bill'].browse(int(bill_id))
        if not bill.exists():
            return {'error': 'not_found'}
        return {
            'id': bill.id,
            'name': bill.name,
            'patient_name': bill.patient_id.name,
            'state': bill.state,
            'total_amount': bill.total_amount,
            'total_display': bill.total_display,
            'lines': [{
                'id': l.id,
                'description': l.description,
                'qty': l.qty,
                'price_unit': l.price_unit,
                'subtotal': l.subtotal,
                'line_type': l.line_type,
            } for l in bill.line_ids],
        }
