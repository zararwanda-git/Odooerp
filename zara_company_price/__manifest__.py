# -*- coding: utf-8 -*-
{
    'name': 'Zara Company Sales Price',
    'version': '19.0.1.1.0',
    'category': 'Sales/Sales',
    'summary': "Show and edit the Sales Price in the active company's currency",
    'description': """
Zara Company Sales Price
========================
Odoo keeps one Sales Price per product, in the currency of the main company.
Products shared between companies therefore show that currency everywhere.

This module shows the Sales Price in the currency of the active company:

* the fixed price of the company's own pricelist, when there is one;
* otherwise the main Sales Price converted with the exchange rate;
* otherwise 0, when no exchange rate is set.

Editing the price from a company that uses another currency saves a fixed price
on that company's pricelist. The main Sales Price is not changed.
    """,
    'author': 'GlobX',
    'website': 'https://www.theglobx.com',
    'license': 'LGPL-3',
    'depends': ['product', 'account', 'point_of_sale'],
    'data': [
        'views/product_views.xml',
    ],
    'installable': True,
    'application': False,
}
