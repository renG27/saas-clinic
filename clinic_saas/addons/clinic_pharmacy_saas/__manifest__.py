{
    'name': 'Clinic Pharmacy SaaS',
    'version': '18.0.1.0.0',
    'summary': 'Add-on Apotek Sederhana — Stok, Batch, Expiry untuk Clinic Core SaaS',
    'author': 'Clinic SaaS Team',
    'category': 'Healthcare',
    'license': 'LGPL-3',
    'depends': ['clinic_core_saas'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'security/record_rules.xml',
        'data/cron_jobs.xml',
        'views/backend_views.xml',
        'views/portal_pharmacy.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'clinic_pharmacy_saas/static/src/js/pharmacy_dashboard.js',
        ],
    },
    'installable': True,
    'auto_install': False,
}
