# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    lindau_openai_api_key = fields.Char(
        string='OpenAI API Key',
        config_parameter='lindau_ai_product.openai_api_key',
        password=True,
    )
    lindau_openai_model = fields.Char(
        string='Modelo OpenAI',
        config_parameter='lindau_ai_product.openai_model',
        default='gpt-5.5',
        help='Modelo usado para generar textos. Ejemplo: gpt-5.5, gpt-5.5-mini.'
    )

    # En Odoo 15 los fields.Text no pueden usar config_parameter directamente
    # en res.config.settings. Por eso se carga/guarda manualmente con
    # get_values() y set_values().
    lindau_product_prompt_template = fields.Text(
        string='Prompt para descripción de producto',
        help='Plantilla del prompt. Puedes usar variables como {{name}}, {{category}}, {{price}}, {{attributes}}, {{description}}, {{internal_reference}} y {{barcode}}.'
    )

    @api.model
    def get_values(self):
        res = super().get_values()
        icp = self.env['ir.config_parameter'].sudo()
        default_prompt = self.env['product.template']._lindau_default_product_prompt_template()
        res.update(
            lindau_product_prompt_template=icp.get_param(
                'lindau_ai_product.product_prompt_template',
                default_prompt
            )
        )
        return res

    def set_values(self):
        super().set_values()
        icp = self.env['ir.config_parameter'].sudo()
        prompt = self.lindau_product_prompt_template or self.env['product.template']._lindau_default_product_prompt_template()
        icp.set_param('lindau_ai_product.product_prompt_template', prompt)
