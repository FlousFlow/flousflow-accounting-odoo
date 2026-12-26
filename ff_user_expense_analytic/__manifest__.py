{
    'name': 'User Expense Analytic Accounts',
    'version': '20.0.1.0.0',
    'category': 'Accounting/Accounting',
    'summary': 'Allocate expense lines to the creator or employee analytic account',
    'author': 'FlousFlow',
    'license': 'LGPL-3',
    'depends': ['account', 'analytic'],
    'data': [
        'security/ir.access.csv',
        'views/user_expense_analytic.xml',
    ],
    'installable': True,
}
