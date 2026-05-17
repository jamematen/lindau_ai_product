# -*- coding: utf-8 -*-
{
    'name': 'Lindau AI Product Descriptions',
    'version': '15.0.1.4.0',
    'category': 'Website/eCommerce',
    'summary': 'Genera descripciones de producto con OpenAI para la tienda web',
    'author': 'Lindau Tejidos',
    'license': 'LGPL-3',
    'depends': ['product', 'website_sale'],
    'data': [
        'views/res_config_settings_views.xml',
        'views/product_template_views.xml',
    ],
    'installable': True,
    'application': False,
}
