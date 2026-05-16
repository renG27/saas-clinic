import json
import time
import logging
from datetime import datetime
from functools import wraps

from odoo import http, fields
from odoo.http import request, Response
from .subdomain import ClinicSubdomainMiddleware

_logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════
# SUBDOMAIN MIDDLEWARE HELPER
# Resolve company dari HTTP Host header di setiap request
# ════════════════════════════════════════════════════════════

def get_company_from_request():
    """
    Baca Host header, resolve ke res.company via clinic_subdomain field.
    Return company record atau False.
    """
    hostname = request.httprequest.host
    return request.env['res.company']._get_company_from_hostname(hostname)


def require_clinic_company(f):
    """
    Decorator untuk route yang harus diakses via subdomain klinik valid.
    Inject clinic_company ke kwargs.
    """
    @wraps(f)
    def wrapper(self, *args, **kwargs):
        company = get_company_from_request()
        if not company:
            return request.render('clinic_core_saas.error_no_clinic', {})
        kwargs['clinic_company'] = company
        return f(self, *args, **kwargs)
    return wrapper


class ClinicController(http.Controller):

    # ════════════════════════════════════════════════════════════
    # TV QUEUE DISPLAY — Public, no auth
    # ════════════════════════════════════════════════════════════

    @http.route('/queue/<int:company_id>', type='http', auth='public', website=True)
    def tv_queue_display(self, company_id, **kwargs):
        company = request.env['res.company'].sudo().browse(company_id)
        if not company.exists() or not company.active:
            return request.not_found()

        today = fields.Date.today()
        # Hanya data non-PII untuk TV publik
        queue_data = request.env['clinic.appointment'].sudo().search_read([
            ('company_id', '=', company_id),
            ('appointment_date', '=', today),
            ('state', 'in', ['waiting', 'in_progress']),
        ], fields=['queue_number', 'state', 'doctor_id'], order='queue_number asc')

        return request.render('clinic_core_saas.tv_queue_template', {
            'company': company,
            'queue_json': json.dumps(queue_data),
        })

    # ════════════════════════════════════════════════════════════
    # SSE — Server-Sent Events untuk real-time update
    # ════════════════════════════════════════════════════════════

    @http.route('/api/v1/queue/stream', type='http', auth='user')
    def queue_stream(self, **kwargs):
        """
        Server-Sent Events endpoint.
        Assistant board dan TV display subscribe ke ini.
        Nginx config: proxy_buffering off; X-Accel-Buffering: no
        """
        company_id = request.env.company.id

        def generate():
            while True:
                try:
                    today = fields.Date.today()
                    queue = request.env['clinic.appointment'].search_read([
                        ('company_id', '=', company_id),
                        ('appointment_date', '=', today),
                        ('state', 'in', ['waiting', 'in_progress']),
                    ], fields=[
                        'id', 'name', 'queue_number', 'state',
                        'patient_id', 'doctor_id', 'visit_type',
                        'in_progress_since',
                    ], order='queue_number asc')

                    # Serialize datetime
                    for item in queue:
                        if item.get('in_progress_since'):
                            item['in_progress_since'] = item['in_progress_since'].isoformat() \
                                if hasattr(item['in_progress_since'], 'isoformat') else str(item['in_progress_since'])

                    yield f"data: {json.dumps({'queue': queue, 'ts': int(time.time())})}\n\n"
                    time.sleep(3)

                except Exception as e:
                    _logger.error('SSE stream error: %s', e)
                    yield f"data: {json.dumps({'error': 'server_error'})}\n\n"
                    time.sleep(5)

        return Response(
            generate(),
            mimetype='text/event-stream',
            headers={
                'Cache-Control': 'no-cache',
                'X-Accel-Buffering': 'no',   # Penting untuk nginx
                'Connection': 'keep-alive',
            },
        )

    # ════════════════════════════════════════════════════════════
    # ETA API — JSON endpoint untuk pasien
    # ════════════════════════════════════════════════════════════

    @http.route('/api/v1/queue/eta', type='json', auth='user')
    def get_eta(self, appointment_id, **kwargs):
        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        if not appt.exists():
            return {'error': 'not_found'}
        # Validasi: hanya pasien yang punya appointment ini
        if appt.patient_id.id != request.env.user.partner_id.id:
            return {'error': 'forbidden'}
        return appt.get_eta_data()

    # ════════════════════════════════════════════════════════════
    # PATIENT PORTAL
    # ════════════════════════════════════════════════════════════

    @http.route('/patient/dashboard', type='http', auth='user', website=True)
    def patient_dashboard(self, **kwargs):
        # Resolve company dari subdomain
        company, subdomain = ClinicSubdomainMiddleware.resolve_company()
        if company:
            ClinicSubdomainMiddleware.switch_company(company)

        partner = request.env.user.partner_id
        if not partner.is_patient:
            return request.redirect('/web')

        appointments = request.env['clinic.appointment'].search([
            ('patient_id', '=', partner.id),
        ], order='appointment_date desc', limit=20)

        # Appointment aktif hari ini
        today = fields.Date.today()
        active_appt = appointments.filtered(
            lambda a: a.appointment_date == today and a.state in ('waiting', 'in_progress')
        )[:1]

        return request.render('clinic_core_saas.patient_dashboard_template', {
            'partner': partner,
            'appointments': appointments,
            'active_appointment': active_appt,
            'today': today,
            'vapid_public_key': request.env['ir.config_parameter'].sudo().get_param('clinic.vapid_public_key', ''),
        })

    @http.route('/patient/appointment/create', type='json', auth='user')
    def create_appointment(self, doctor_id, appointment_date, slot, visit_type='new', notes='', **kwargs):
        partner = request.env.user.partner_id
        if not partner.is_patient:
            return {'error': 'not_patient'}

        try:
            appt = request.env['clinic.appointment'].create({
                'patient_id': partner.id,
                'doctor_id': int(doctor_id),
                'appointment_date': appointment_date,
                'appointment_slot': slot,
                'visit_type': visit_type,
                'notes': notes,
                'source': 'online',
                'company_id': request.env.company.id,
            })
            return {'success': True, 'appointment_id': appt.id, 'name': appt.name}
        except Exception as e:
            _logger.error('Gagal buat appointment: %s', e)
            return {'error': str(e)}

    @http.route('/patient/doctors', type='json', auth='user')
    def get_doctors(self, **kwargs):
        """List dokter aktif hari ini untuk form booking."""
        doctors = request.env['hr.employee'].search_read([
            ('is_doctor', '=', True),
            ('active_today', '=', True),
            ('company_id', 'in', request.env.user.company_ids.ids),
        ], fields=['id', 'name', 'specialty', 'avg_consult_time', 'consultation_fee'])
        return {'doctors': doctors}

    # ════════════════════════════════════════════════════════════
    # ASSISTANT BOARD
    # ════════════════════════════════════════════════════════════

    @http.route('/assistant/board', type='http', auth='user', website=True)
    def assistant_board(self, **kwargs):
        company, _ = ClinicSubdomainMiddleware.resolve_company()
        if company:
            ClinicSubdomainMiddleware.switch_company(company)

        if not request.env.user.has_group('clinic_core_saas.clinic_group_assistant'):
            return request.redirect('/web')

        today = fields.Date.today()
        queue = request.env['clinic.appointment'].search([
            ('appointment_date', '=', today),
            ('state', 'in', ['waiting', 'in_progress']),
        ], order='queue_number asc')

        initial_state = {
            'queue': [self._serialize_appt(a) for a in queue],
            'today': str(today),
            'company_id': request.env.company.id,
            'csrf_token': request.csrf_token(),
        }

        return request.render('clinic_core_saas.assistant_board_template', {
            'initial_state_json': json.dumps(initial_state),
        })

    @http.route('/assistant/appointment/confirm', type='json', auth='user')
    def confirm_appointment(self, appointment_id, **kwargs):
        """Walk-in check-in: draft → waiting."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_assistant'):
            return {'error': 'unauthorized'}
        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        if not appt.exists():
            return {'error': 'not_found'}
        appt.action_confirm()
        return {'success': True, 'queue_number': appt.queue_number, 'state': appt.state}

    @http.route('/assistant/appointment/call', type='json', auth='user')
    def call_patient(self, appointment_id, **kwargs):
        """waiting → in_progress + trigger push + WA."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_assistant'):
            return {'error': 'unauthorized'}
        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        if not appt.exists():
            return {'error': 'not_found'}
        appt.action_call()
        return {'success': True, 'state': appt.state}

    @http.route('/assistant/appointment/done', type='json', auth='user')
    def done_appointment(self, appointment_id, **kwargs):
        """in_progress → done."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_assistant'):
            return {'error': 'unauthorized'}
        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        if not appt.exists():
            return {'error': 'not_found'}
        appt.action_done()
        return {'success': True}

    @http.route('/assistant/appointment/no_show', type='json', auth='user')
    def no_show_appointment(self, appointment_id, **kwargs):
        if not request.env.user.has_group('clinic_core_saas.clinic_group_assistant'):
            return {'error': 'unauthorized'}
        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        appt.action_no_show()
        return {'success': True}

    @http.route('/assistant/walkin/create', type='json', auth='user')
    def create_walkin(self, patient_id, doctor_id, **kwargs):
        """Buat appointment walk-in langsung waiting."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_assistant'):
            return {'error': 'unauthorized'}
        today = fields.Date.today()
        appt = request.env['clinic.appointment'].create({
            'patient_id': int(patient_id),
            'doctor_id': int(doctor_id),
            'appointment_date': today,
            'source': 'walkin',
            'state': 'draft',
            'company_id': request.env.company.id,
        })
        appt.action_confirm()  # Langsung confirm → assign queue number
        return {'success': True, 'queue_number': appt.queue_number, 'appointment_id': appt.id}

    # ════════════════════════════════════════════════════════════
    # DOCTOR WORKSPACE
    # ════════════════════════════════════════════════════════════

    @http.route('/doctor/workspace', type='http', auth='user', website=True)
    def doctor_workspace(self, **kwargs):
        company, _ = ClinicSubdomainMiddleware.resolve_company()
        if company:
            ClinicSubdomainMiddleware.switch_company(company)

        if not request.env.user.has_group('clinic_core_saas.clinic_group_doctor'):
            return request.redirect('/web')

        employee = request.env['hr.employee'].search([
            ('user_id', '=', request.env.user.id),
            ('is_doctor', '=', True),
        ], limit=1)

        if not employee:
            return request.redirect('/web')

        today = fields.Date.today()
        current_appt = request.env['clinic.appointment'].search([
            ('doctor_id', '=', employee.id),
            ('state', '=', 'in_progress'),
            ('appointment_date', '=', today),
        ], limit=1)

        waiting_count = request.env['clinic.appointment'].search_count([
            ('doctor_id', '=', employee.id),
            ('state', '=', 'waiting'),
            ('appointment_date', '=', today),
        ])

        return request.render('clinic_core_saas.doctor_workspace_template', {
            'employee': employee,
            'current_appointment': current_appt,
            'waiting_count': waiting_count,
            'csrf_token': request.csrf_token(),
        })

    @http.route('/doctor/appointment/save', type='json', auth='user')
    def save_appointment(self, appointment_id, mark_done=False, **kwargs):
        """Simpan catatan + optionally mark done. Add-on EMR akan extend ini."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_doctor'):
            return {'error': 'unauthorized'}
        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        if not appt.exists():
            return {'error': 'not_found'}
        if mark_done:
            appt.action_done()
        return {'success': True, 'state': appt.state}

    # ════════════════════════════════════════════════════════════
    # WEB PUSH SUBSCRIPTION
    # ════════════════════════════════════════════════════════════

    @http.route('/api/v1/push/subscribe', type='json', auth='user')
    def push_subscribe(self, subscription, **kwargs):
        partner = request.env.user.partner_id
        try:
            request.env['clinic.push.subscription'].register_subscription(
                partner_id=partner.id,
                company_id=request.env.company.id,
                subscription_data=subscription,
                user_agent=request.httprequest.user_agent.string or '',
            )
            return {'success': True}
        except Exception as e:
            _logger.error('Gagal register push subscription: %s', e)
            return {'error': str(e)}

    @http.route('/api/v1/push/unsubscribe', type='json', auth='user')
    def push_unsubscribe(self, endpoint, **kwargs):
        sub = request.env['clinic.push.subscription'].search([
            ('endpoint', '=', endpoint),
            ('partner_id', '=', request.env.user.partner_id.id),
        ], limit=1)
        if sub:
            sub.unlink()
        return {'success': True}

    # ════════════════════════════════════════════════════════════
    # WA SESSION MANAGEMENT (Manager only)
    # ════════════════════════════════════════════════════════════

    @http.route('/clinic/wa/session/qr', type='http', auth='user', website=True)
    def wa_session_qr(self, **kwargs):
        """Halaman untuk manager scan QR atau input pairing code."""
        if not request.env.user.has_group('clinic_core_saas.clinic_group_manager'):
            return request.redirect('/web')
        company = request.env.company
        return request.render('clinic_core_saas.wa_session_template', {
            'company': company,
            'csrf_token': request.csrf_token(),
        })

    @http.route('/api/v1/wa/session/status', type='json', auth='user')
    def wa_session_status(self, **kwargs):
        if not request.env.user.has_group('clinic_core_saas.clinic_group_manager'):
            return {'error': 'unauthorized'}
        company = request.env.company
        return {
            'status': company.wa_session_status,
            'company_id': company.id,
            'company_name': company.name,
        }

    # ════════════════════════════════════════════════════════════
    # UTILITIES
    # ════════════════════════════════════════════════════════════

    def _serialize_appt(self, appt):
        """Serialize appointment ke dict untuk JSON/Alpine.js."""
        return {
            'id': appt.id,
            'name': appt.name,
            'queue_number': appt.queue_number,
            'state': appt.state,
            'patient_name': appt.patient_id.name,
            'patient_wa': appt.patient_id.wa_number or '',
            'doctor_name': appt.doctor_id.name,
            'visit_type': appt.visit_type,
            'in_progress_since': (
                appt.in_progress_since.isoformat()
                if appt.in_progress_since else None
            ),
        }
