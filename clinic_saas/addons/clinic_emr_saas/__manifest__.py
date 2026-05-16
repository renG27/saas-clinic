{
    'name': 'Clinic EMR SaaS',
    'version': '18.0.1.0.0',
    'summary': 'Add-on Rekam Medis (SOAP + Attachment) untuk Clinic Core SaaS',
    'author': 'Clinic SaaS Team',
    'category': 'Healthcare',
    'license': 'LGPL-3',
    'depends': ['clinic_core_saas'],
    'data': [
        'security/ir.model.access.csv',
        'security/record_rules.xml',
        'views/backend_views.xml',
        'views/portal_doctor_emr.xml',
    ],
    'installable': True,
    'auto_install': False,
}
