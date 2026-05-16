#!/usr/bin/env python3
"""
CLINIC SAAS — Add New Clinic Script
Jalankan dari dalam container Odoo:
  docker exec -it clinic_odoo python3 /mnt/extra-addons/scripts/add_clinic.py

Atau dari host:
  docker exec -i clinic_odoo python3 - < scripts/add_clinic.py
"""

import sys
import os

# ── Config — edit sesuai kebutuhan ───────────────────────────
DB_NAME      = os.environ.get('DB_NAME', 'klinik_production')
ADMIN_UID    = 1   # Odoo superuser

NEW_CLINICS = [
    # (nama_klinik, subdomain, email_admin, timezone)
    ("RSUD Kota Semarang",  "rsudkota",    "admin@rsudkota.klinikku.com",   "Asia/Jakarta"),
    ("Klinik Sehat Bersama","kliniksehat", "admin@kliniksehat.klinikku.com","Asia/Jakarta"),
    ("Apotek Plus Medika",  "apotekplus",  "admin@apotekplus.klinikku.com", "Asia/Jakarta"),
    # Tambah klinik baru di sini...
]

# ─────────────────────────────────────────────────────────────

def main():
    import odoo
    from odoo.tools import config

    config.parse_config(['-c', '/etc/odoo/odoo.conf'])
    odoo.cli.server.report_configuration()

    from odoo import registry, api, SUPERUSER_ID
    from odoo.tools import DEFAULT_SERVER_DATE_FORMAT

    reg = registry(DB_NAME)

    with reg.cursor() as cr:
        env = api.Environment(cr, SUPERUSER_ID, {})

        for name, subdomain, email, tz in NEW_CLINICS:
            # Cek apakah sudah ada
            existing = env['res.company'].search([
                ('clinic_subdomain', '=', subdomain)
            ], limit=1)

            if existing:
                print(f"  SKIP: {subdomain} sudah ada ({existing.name})")
                continue

            # Buat company baru
            company = env['res.company'].create({
                'name': name,
                'clinic_subdomain': subdomain,
                'email': email,
                'tz': tz,
                'push_enabled': True,
                'wa_gateway_url': 'http://clinic_wa_gateway:3000',
                'wa_session_status': 'not_init',
            })
            print(f"  CREATED: {company.name} → {subdomain}.klinikku.com (id={company.id})")

            # Buat user admin untuk klinik ini
            manager_user = env['res.users'].create({
                'name': f'Manager {name}',
                'login': email,
                'email': email,
                'company_id': company.id,
                'company_ids': [(4, company.id)],
                'groups_id': [(4, env.ref('clinic_core_saas.clinic_group_manager').id)],
                'tz': tz,
            })
            print(f"    User manager: {email}")

            # Copy WA templates default dari main company ke company baru
            main_company = env.ref('base.main_company')
            templates = env['clinic.wa.template'].search([
                ('company_id', '=', main_company.id)
            ])
            for tmpl in templates:
                env['clinic.wa.template'].create({
                    'name': tmpl.name,
                    'company_id': company.id,
                    'trigger_type': tmpl.trigger_type,
                    'body_text': tmpl.body_text,
                })
            print(f"    WA templates copied: {len(templates)}")

        cr.commit()
        print("\nDone!")


if __name__ == '__main__':
    main()
