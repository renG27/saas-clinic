{
    'name': 'Clinic Core SaaS',
    'version': '18.0.1.0.0',
    'summary': 'Core engine untuk SaaS Klinik — Queue, Multi-Tenant, Headless UI',
    'description': """
        Modul inti SaaS Klinik Odoo 18.
        Fitur: manajemen antrean, WA otomatis, Web Push Notification,
        multi-tenant (multi-company), dan headless UI via QWeb + Alpine.js.
    """,
    'author': 'Clinic SaaS Team',
    'category': 'Healthcare',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'mail', 'hr'],
    'data': [
        # Security — load pertama
        'security/security_groups.xml',
        'security/ir.model.access.csv',
        'security/record_rules.xml',
        # Data
        'data/sequences.xml',
        'data/cron_jobs.xml',
        'data/default_wa_templates.xml',
        # Views (backend minimalis)
        'views/backend_views.xml',
        'views/super_admin_views.xml',
        # Portal templates (QWeb)
        'views/portal_tv_queue.xml',
        'views/portal_patient.xml',
        'views/portal_assistant.xml',
        'views/portal_doctor.xml',
        'views/wa_session_template.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            # Alpine.js self-hosted
            'clinic_core_saas/static/src/lib/alpine.min.js',
            # Portal CSS
            'clinic_core_saas/static/src/css/clinic_portal.css',
            # JS components
            'clinic_core_saas/static/src/js/push_manager.js',
            'clinic_core_saas/static/src/js/assistant_board.js',
            'clinic_core_saas/static/src/js/patient_queue.js',
            'clinic_core_saas/static/src/js/tv_queue.js',
        ],
    },
    'installable': True,
    'auto_install': False,
    'application': True,
}
