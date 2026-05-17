# -*- coding: utf-8 -*-
import json
import logging
import re
from html import escape
import urllib.error
import urllib.request

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    lindau_ai_last_prompt = fields.Text(string='Último prompt IA', readonly=True, copy=False)
    lindau_ai_last_response = fields.Text(string='Última respuesta IA', readonly=True, copy=False)
    lindau_ai_review_notes = fields.Text(string='Notas internas IA', copy=False)

    def action_lindau_generate_ai_description(self):
        for product in self:
            result = product._lindau_generate_ai_description()
            website_description = product._lindau_prepare_website_description_html(
                result.get('website_description') or product.website_description or ''
            )
            product.write({
                'website_description': website_description,
                'website_meta_title': result.get('meta_title') or product.website_meta_title,
                'website_meta_description': result.get('meta_description') or product.website_meta_description,
                'website_meta_keywords': result.get('meta_keywords') or product.website_meta_keywords,
                'lindau_ai_review_notes': result.get('review_notes') or '',
            })
        return True

    def _lindau_generate_ai_description(self):
        self.ensure_one()
        api_key = self.env['ir.config_parameter'].sudo().get_param('lindau_ai_product.openai_api_key')
        model = self.env['ir.config_parameter'].sudo().get_param('lindau_ai_product.openai_model') or 'gpt-5.5'
        if not api_key:
            raise UserError(_('Configura primero la API Key de OpenAI en Ajustes.'))

        prompt = self._lindau_build_product_prompt()
        payload = self._lindau_build_openai_payload(model, prompt)
        raw_response = self._lindau_call_openai(api_key, payload)
        content = self._lindau_extract_response_text(raw_response)
        data = self._lindau_parse_json(content)

        self.write({
            'lindau_ai_last_prompt': prompt,
            'lindau_ai_last_response': content,
        })
        return data

    def _lindau_default_product_prompt_template(self):
        return """
Eres redactor experto en tejidos para la tienda Lindau Tejidos.
Genera textos para una ficha de producto de ecommerce en español.

Datos del producto:
- Nombre: {{name}}
- Categoría interna: {{category}}
- Precio: {{price}}
- Atributos: {{attributes}}
- Descripción actual: {{description}}

Instrucciones:
- Tono elegante, cercano y comercial.
- No inventes composición, ancho ni características técnicas si no aparecen en los datos o no se deducen claramente.
- Si falta algún dato técnico importante, indícalo en review_notes.
- IMPORTANTE: website_description debe contener HTML válido y limpio, no Markdown.
- No uses símbolos Markdown como ##, ###, ** ni guiones para listas sin <ul><li>.
- SÍ puedes usar emojis Unicode normales dentro del HTML.
- Usa una estructura similar a esta: <h2>...</h2><p>...</p><h3>✨ Características principales</h3><ul><li>🌿 <strong>Composición:</strong> ...</li></ul><h3>✂ Ideas para confeccionar</h3><ul><li>...</li></ul><h3>🧵 Consejos de confección y cuidado</h3><p>...</p>
- Optimiza para SEO sin sonar artificial.
- Devuelve exclusivamente un JSON válido con estas claves:
  website_description, meta_title, meta_description, meta_keywords, review_notes.
""".strip()

    def _lindau_build_product_prompt(self):
        self.ensure_one()
        category = self.categ_id.display_name if self.categ_id else ''
        attributes = []
        for line in self.attribute_line_ids:
            values = ', '.join(line.value_ids.mapped('name'))
            attributes.append('%s: %s' % (line.attribute_id.name, values))

        template = self.env['ir.config_parameter'].sudo().get_param(
            'lindau_ai_product.product_prompt_template'
        ) or self._lindau_default_product_prompt_template()

        values = {
            '{{name}}': self.display_name or '',
            '{{category}}': category,
            '{{price}}': str(self.list_price or ''),
            '{{attributes}}': '; '.join(attributes),
            '{{description}}': self.description_sale or self.website_description or '',
            '{{internal_reference}}': self.default_code or '',
            '{{barcode}}': self.barcode or '',
        }
        prompt = template
        for placeholder, value in values.items():
            prompt = prompt.replace(placeholder, value)

        prompt += '''

Formato obligatorio para la respuesta:
- La clave website_description debe ser HTML válido para Odoo Website.
- No uses Markdown: nada de ##, ###, ** ni listas con guiones.
- SÍ puedes usar emojis Unicode normales.
- Usa etiquetas HTML reales: <h2>, <h3>, <p>, <ul>, <li>, <strong>.
- No incluyas <html>, <body>, estilos CSS ni scripts.
- No añadas clases CSS: el módulo aplicará el formato visual de Odoo automáticamente.
'''
        return prompt

    def _lindau_build_openai_payload(self, model, prompt):
        content = [{'type': 'input_text', 'text': prompt}]
        if self.image_1920:
            image_b64 = self.image_1920.decode() if isinstance(self.image_1920, bytes) else self.image_1920
            content.append({
                'type': 'input_image',
                'image_url': 'data:image/png;base64,%s' % image_b64,
            })
        return {
            'model': model,
            'input': [{
                'role': 'user',
                'content': content,
            }],
            'text': {
                'format': {
                    'type': 'json_schema',
                    'name': 'product_description',
                    'schema': {
                        'type': 'object',
                        'additionalProperties': False,
                        'properties': {
                            'website_description': {'type': 'string'},
                            'meta_title': {'type': 'string'},
                            'meta_description': {'type': 'string'},
                            'meta_keywords': {'type': 'string'},
                            'review_notes': {'type': 'string'},
                        },
                        'required': ['website_description', 'meta_title', 'meta_description', 'meta_keywords', 'review_notes'],
                    },
                }
            },
        }

    def _lindau_call_openai(self, api_key, payload):
        request = urllib.request.Request(
            'https://api.openai.com/v1/responses',
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Authorization': 'Bearer %s' % api_key,
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            body = error.read().decode('utf-8')
            _logger.exception('OpenAI HTTP error: %s', body)
            raise UserError(_('OpenAI ha devuelto un error: %s') % body)
        except Exception as error:
            _logger.exception('OpenAI connection error')
            raise UserError(_('No se ha podido conectar con OpenAI: %s') % error)

    def _lindau_extract_response_text(self, raw_response):
        if raw_response.get('output_text'):
            return raw_response['output_text']
        chunks = []
        for item in raw_response.get('output', []):
            for content in item.get('content', []):
                if content.get('type') in ('output_text', 'text') and content.get('text'):
                    chunks.append(content['text'])
        if not chunks:
            raise UserError(_('OpenAI no ha devuelto texto utilizable.'))
        return '\n'.join(chunks)

    def _lindau_prepare_website_description_html(self, description):
        """Devuelve HTML apto para website_description.

        La IA debería devolver HTML, pero esta capa corrige respuestas en Markdown
        y añade formato visual Odoo para mantener consistencia entre fichas.
        """
        description = (description or '').strip()
        if not description:
            return ''

        if re.search(r'<\s*(p|h2|h3|ul|ol|li|strong|br|section|div)\b', description, re.I):
            description = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', description)
            description = re.sub(r'(^|\n)#{2,6}\s*', r'\1', description)
            return self._lindau_apply_odoo_website_format(description)

        text = re.sub(r'\s+#{2,6}\s+', '\n\n## ', description)
        text = re.sub(r'\s+-\s+', '\n- ', text)
        text = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', text)

        html_parts = []
        list_items = []

        def flush_list():
            if list_items:
                html_parts.append('<ul>%s</ul>' % ''.join('<li>%s</li>' % item for item in list_items))
                list_items[:] = []

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                flush_list()
                continue
            if line.startswith('## '):
                flush_list()
                html_parts.append('<h2>%s</h2>' % escape(line[3:].strip()))
            elif line.startswith('### '):
                flush_list()
                html_parts.append('<h3>%s</h3>' % escape(line[4:].strip()))
            elif line.startswith('- '):
                item = escape(line[2:].strip())
                item = item.replace('&lt;strong&gt;', '<strong>').replace('&lt;/strong&gt;', '</strong>')
                list_items.append(item)
            else:
                flush_list()
                paragraph = escape(line)
                paragraph = paragraph.replace('&lt;strong&gt;', '<strong>').replace('&lt;/strong&gt;', '</strong>')
                html_parts.append('<p>%s</p>' % paragraph)

        flush_list()
        return self._lindau_apply_odoo_website_format(''.join(html_parts))

    def _lindau_apply_odoo_website_format(self, html):
        """Aplica envoltura y clases visuales compatibles con Odoo Website."""
        html = (html or '').strip()
        if not html:
            return ''
        if 'lindau-ai-product-description' in html:
            return html

        html = re.sub(r'</?(?:html|body)[^>]*>', '', html, flags=re.I).strip()

        def add_class(match, extra_classes):
            tag = match.group(1)
            attrs = match.group(2) or ''
            class_match = re.search(r'class=["\']([^"\']*)["\']', attrs, flags=re.I)
            if class_match:
                current = class_match.group(1)
                classes = (current + ' ' + extra_classes).strip()
                attrs = re.sub(r'class=["\'][^"\']*["\']', 'class="%s"' % classes, attrs, flags=re.I)
            else:
                attrs = (attrs + ' class="%s"' % extra_classes).rstrip()
            return '<%s%s>' % (tag, attrs)

        replacements = [
            (r'<(h2)([^>]*)>', 'mt16 mb16'),
            (r'<(h3)([^>]*)>', 'mt24 mb12'),
            (r'<(p)([^>]*)>', 'mb16'),
            (r'<(ul)([^>]*)>', 'mb16'),
            (r'<(li)([^>]*)>', 'mb8'),
        ]
        for pattern, classes in replacements:
            html = re.sub(pattern, lambda m, c=classes: add_class(m, c), html, flags=re.I)

        return '''<div class="oe_structure lindau-ai-product-description">
<section class="s_text_block pt16 pb16">
<div class="container">
<div class="row">
<div class="col-lg-10 mx-auto">
%s
</div>
</div>
</div>
</section>
</div>''' % html

    def _lindau_parse_json(self, content):
        try:
            return json.loads(content)
        except Exception:
            start = content.find('{')
            end = content.rfind('}')
            if start >= 0 and end > start:
                try:
                    return json.loads(content[start:end + 1])
                except Exception:
                    pass
            raise UserError(_('La respuesta de OpenAI no era JSON válido:\n%s') % content)
