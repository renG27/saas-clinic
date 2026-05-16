import base64
import logging
from odoo import http, fields
from odoo.http import request

_logger = logging.getLogger(__name__)

MAX_FILES_PER_APPT = 10
MAX_FILE_SIZE_MB = 5
ALLOWED_MIME = {'image/jpeg', 'image/png', 'image/webp', 'application/pdf'}


class ClinicEMRController(http.Controller):

    @http.route('/doctor/appointment/save', type='json', auth='user', website=True)
    def save_soap(self, appointment_id,
                  subjective='', objective='', assessment='', plan='',
                  vital_bp_systolic=None, vital_bp_diastolic=None,
                  vital_heart_rate=None, vital_temperature=None,
                  vital_spo2=None, vital_weight=None, vital_height=None,
                  mark_done=False, **kwargs):
        """
        Override route dari clinic_core_saas.
        Simpan SOAP + vital signs + set emr_completed.
        """
        if not request.env.user.has_group('clinic_core_saas.clinic_group_doctor'):
            return {'error': 'unauthorized'}

        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        if not appt.exists():
            return {'error': 'not_found'}

        # Verifikasi dokter yang login adalah dokter appointment ini
        employee = request.env['hr.employee'].search([
            ('user_id', '=', request.env.user.id),
            ('is_doctor', '=', True),
        ], limit=1)
        if not employee or appt.doctor_id.id != employee.id:
            return {'error': 'forbidden'}

        vals = {
            'medical_subjective': subjective,
            'medical_objective': objective,
            'medical_assessment': assessment,
            'medical_plan': plan,
        }

        # Tanda vital — hanya update jika dikirim
        if vital_bp_systolic  is not None: vals['vital_bp_systolic']  = int(vital_bp_systolic)
        if vital_bp_diastolic is not None: vals['vital_bp_diastolic'] = int(vital_bp_diastolic)
        if vital_heart_rate   is not None: vals['vital_heart_rate']   = int(vital_heart_rate)
        if vital_temperature  is not None: vals['vital_temperature']  = float(vital_temperature)
        if vital_spo2         is not None: vals['vital_spo2']         = int(vital_spo2)
        if vital_weight       is not None: vals['vital_weight']       = float(vital_weight)
        if vital_height       is not None: vals['vital_height']       = float(vital_height)

        appt.write(vals)

        if mark_done:
            appt.action_done()

        return {
            'success': True,
            'state': appt.state,
            'emr_completed': appt.emr_completed,
            'bmi': appt.vital_bmi,
        }

    @http.route('/doctor/appointment/upload', type='http', auth='user', methods=['POST'])
    def upload_attachment(self, appointment_id, ufile=None, **kwargs):
        """Upload foto resep / tindakan ke ir.attachment."""
        import json
        from werkzeug.exceptions import BadRequest

        if not request.env.user.has_group('clinic_core_saas.clinic_group_doctor'):
            return request.make_response(
                json.dumps({'error': 'unauthorized'}),
                headers=[('Content-Type', 'application/json')],
                status=401,
            )

        if not ufile:
            return request.make_response(
                json.dumps({'error': 'no_file'}),
                headers=[('Content-Type', 'application/json')],
                status=400,
            )

        appt = request.env['clinic.appointment'].browse(int(appointment_id))
        if not appt.exists():
            return request.make_response(
                json.dumps({'error': 'not_found'}),
                headers=[('Content-Type', 'application/json')],
                status=404,
            )

        # Validasi jumlah file
        if len(appt.medical_attachment_ids) >= MAX_FILES_PER_APPT:
            return request.make_response(
                json.dumps({'error': f'Maksimal {MAX_FILES_PER_APPT} file per appointment'}),
                headers=[('Content-Type', 'application/json')],
                status=400,
            )

        # Baca file
        file_data = ufile.read()
        file_size = len(file_data)
        mime_type = ufile.mimetype or 'application/octet-stream'

        # Validasi
        try:
            request.env['ir.attachment'].validate_clinic_attachment(mime_type, file_size)
        except Exception as e:
            return request.make_response(
                json.dumps({'error': str(e)}),
                headers=[('Content-Type', 'application/json')],
                status=400,
            )

        # Buat attachment
        attachment = request.env['ir.attachment'].create({
            'name': ufile.filename,
            'type': 'binary',
            'datas': base64.b64encode(file_data).decode(),
            'mimetype': mime_type,
            'res_model': 'clinic.appointment',
            'res_id': appt.id,
        })

        # Link ke appointment
        appt.medical_attachment_ids = [(4, attachment.id)]

        return request.make_response(
            json.dumps({
                'success': True,
                'attachment_id': attachment.id,
                'name': attachment.name,
                'url': f'/web/content/{attachment.id}?download=false',
            }),
            headers=[('Content-Type', 'application/json')],
        )
