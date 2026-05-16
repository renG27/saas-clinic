import logging
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class ClinicSubdomainMiddleware(http.Controller):

    @staticmethod
    def resolve_company():
        """
        Resolve company dari request saat ini.
        Satu method — bekerja di dev dan prod.

        Dev:  baca ?company_id=X dari URL
        Prod: baca X-Clinic-Subdomain header (di-set nginx dari subdomain)
        """
        company = request.env['res.company']._resolve_company_from_request(
            request.httprequest
        )
        return company

    @staticmethod
    def switch_company(company):
        """
        Switch Odoo env ke company yang ditemukan.
        Semua ORM query sesudah ini ter-filter ke company ini.
        """
        if not company:
            return
        if company.id in request.env.user.company_ids.ids:
            request.update_env(company=company)
        else:
            _logger.warning(
                'User %s tidak punya akses ke company %s',
                request.env.user.login, company.name
            )

    @staticmethod
    def get_clinic_url(company, path=''):
        """
        Generate URL yang benar untuk company ini.
        Dev:  http://localhost:8080{path}?company_id={id}
        Prod: https://{subdomain}.klinikku.com{path}
        """
        params = request.env['ir.config_parameter'].sudo()
        app_env = params.get_param('clinic.app_env', 'dev')

        if app_env == 'prod' and company.clinic_subdomain:
            base_domain = params.get_param('clinic.base_domain', '')
            return f'https://{company.clinic_subdomain}.{base_domain}{path}'
        else:
            base_url = params.get_param('web.base.url', 'http://localhost:8080')
            sep = '&' if '?' in path else '?'
            return f'{base_url}{path}{sep}company_id={company.id}'
