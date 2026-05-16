{
    'name': 'Clinic Billing SaaS',
    'version': '18.0.1.0.0',
    'summary': 'Kasir POS ringan + QRIS untuk klinik — tanpa modul account bawaan Odoo',
    'author': 'Clinic SaaS Team',
    'category': 'Healthcare',
    'license': 'LGPL-3',
    'depends': ['clinic_core_saas', 'clinic_pharmacy_saas'],
    'data': [
        'security/ir.model.access.csv',
        'security/record_rules.xml',
        'data/sequences.xml',
        'views/backend_views.xml',
        'views/portal_cashier.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'clinic_billing_saas/static/src/js/cashier_pos.js',
        ],
    },
    'installable': True,
    'auto_install': False,
}
