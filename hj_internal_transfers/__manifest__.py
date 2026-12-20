{
    'name': 'Health Jewel Internal Transfers',
    'version': '20.0.1.0.0',
    'author': 'FlousFlow',
    'summary': 'Separate internal transfers from customer and vendor payments',
    'depends': ['account', 'flousflow_accounting'],
    'data': ['views/payment_navigation.xml'],
    'post_init_hook': 'post_init_hook',
    'license': 'LGPL-3',
    'installable': True,
}
