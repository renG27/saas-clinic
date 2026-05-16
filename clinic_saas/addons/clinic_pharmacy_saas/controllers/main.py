import json
import logging
from odoo import http, fields
from odoo.http import request

_logger = logging.getLogger(__name__)


class ClinicPharmacyController(http.Controller):

    @http.route('/pharmacy/dashboard', type='http', auth='user', website=True)
    def pharmacy_dashboard(self, **kwargs):
        if not request.env.user.has_group('clinic_core_saas.clinic_group_pharmacist'):
            return request.redirect('/web')

        from datetime import timedelta, date
        today = date.today()
        threshold_expiry = today + timedelta(days=30)

        # Batch hampir kadaluarsa (≤30 hari)
        near_expiry = request.env['clinic.medicine.batch'].search([
            ('company_id', 'in', request.env.user.company_ids.ids),
            ('expiry_date', '>=', fields.Date.today()),
            ('expiry_date', '<=', threshold_expiry),
            ('qty_available', '>', 0),
        ], order='expiry_date asc')

        # Batch sudah kadaluarsa, stok masih ada
        expired = request.env['clinic.medicine.batch'].search([
            ('company_id', 'in', request.env.user.company_ids.ids),
            ('expiry_date', '<', fields.Date.today()),
            ('qty_available', '>', 0),
        ])

        # Obat stok rendah
        all_medicines = request.env['clinic.medicine'].search([
            ('company_id', 'in', request.env.user.company_ids.ids),
            ('active', '=', True),
        ])
        low_stock = all_medicines.filtered(
            lambda m: m.total_stock <= m.low_stock_threshold
        )

        initial_state = {
            'csrf_token': request.csrf_token(),
            'near_expiry_count': len(near_expiry),
            'expired_count': len(expired),
            'low_stock_count': len(low_stock),
        }

        return request.render('clinic_pharmacy_saas.pharmacy_dashboard_template', {
            'near_expiry': near_expiry,
            'expired': expired,
            'low_stock': low_stock,
            'initial_state_json': json.dumps(initial_state),
        })

    @http.route('/pharmacy/stock/in', type='json', auth='user')
    def stock_in(self, medicine_id, batch_number, expiry_date, qty, note='', **kwargs):
        """Penerimaan stok baru."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_pharmacist'):
            return {'error': 'unauthorized'}
        try:
            # Cari atau buat batch
            batch = request.env['clinic.medicine.batch'].search([
                ('medicine_id', '=', int(medicine_id)),
                ('batch_number', '=', batch_number),
                ('company_id', '=', request.env.company.id),
            ], limit=1)

            if not batch:
                batch = request.env['clinic.medicine.batch'].create({
                    'medicine_id': int(medicine_id),
                    'batch_number': batch_number,
                    'expiry_date': expiry_date,
                    'qty_available': 0,
                    'company_id': request.env.company.id,
                })

            request.env['clinic.stock.move'].create({
                'batch_id': batch.id,
                'move_type': 'in',
                'qty': float(qty),
                'note': note or f'Penerimaan stok batch {batch_number}',
                'company_id': request.env.company.id,
            })

            return {
                'success': True,
                'batch_id': batch.id,
                'qty_available': batch.qty_available,
            }
        except Exception as e:
            _logger.error('Stock in error: %s', e)
            return {'error': str(e)}

    @http.route('/pharmacy/stock/out', type='json', auth='user')
    def stock_out(self, batch_id, qty, appointment_id=None, note='', **kwargs):
        """Pengeluaran stok (diresepkan atau rusak)."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_pharmacist'):
            return {'error': 'unauthorized'}
        try:
            vals = {
                'batch_id': int(batch_id),
                'move_type': 'out',
                'qty': float(qty),
                'note': note,
                'company_id': request.env.company.id,
            }
            if appointment_id:
                vals['appointment_id'] = int(appointment_id)

            request.env['clinic.stock.move'].create(vals)
            batch = request.env['clinic.medicine.batch'].browse(int(batch_id))
            return {'success': True, 'qty_remaining': batch.qty_available}
        except Exception as e:
            return {'error': str(e)}

    @http.route('/pharmacy/api/search', type='json', auth='user')
    def search_medicine(self, query='', **kwargs):
        """Autocomplete search obat untuk form resep."""
        if not query or len(query) < 2:
            return {'medicines': []}
        medicines = request.env['clinic.medicine'].search_read([
            ('name', 'ilike', query),
            ('active', '=', True),
            ('company_id', 'in', request.env.user.company_ids.ids),
        ], fields=['id', 'name', 'uom', 'price_sell', 'total_stock'], limit=10)
        return {'medicines': medicines}
