# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import formatLang


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    company_price_currency_id = fields.Many2one(
        'res.currency', string='Company Price Currency',
        compute='_compute_company_price_currency_id')
    has_company_price = fields.Boolean(
        compute='_compute_company_price_currency_id',
        help="The active company does not use the currency of the main Sales Price.")
    company_list_price = fields.Float(
        'Company Sales Price', min_display_digits='Product Price',
        compute='_compute_company_list_price', inverse='_inverse_company_list_price',
        help="Sales Price in the currency of the active company.\n"
             "It is the fixed price of the company's pricelist, or else the main "
             "Sales Price converted with the exchange rate, or else 0 when no "
             "exchange rate is set.\n"
             "Changing it only changes the price of the active company. "
             "Set it to 0 to go back to the converted price.")

    @api.depends('company_id')
    @api.depends_context('company')
    def _compute_company_price_currency_id(self):
        currency = self.env.company.currency_id
        for template in self:
            template.company_price_currency_id = currency
            template.has_company_price = template.currency_id != currency

    @api.depends('list_price', 'company_id', 'pricelist_rule_ids.fixed_price')
    @api.depends_context('company')
    def _compute_company_list_price(self):
        currency = self.env.company.currency_id
        same_currency = self.filtered(lambda t: not t.has_company_price)
        for template in same_currency:
            template.company_list_price = template.list_price

        others = self - same_currency
        # In the form, the records being edited are copies of the saved ones: use
        # the saved product to find its pricelist price.
        saved = others._origin
        pricelist = self.env['product.pricelist']._get_company_price_pricelist()
        prices = pricelist._compute_price_rule(saved.sudo(), 1.0, currency=currency) if saved else {}
        for template in others:
            if template._origin.id in prices:
                template.company_list_price = pricelist._get_company_price(
                    *prices[template._origin.id], template.currency_id)
            else:
                template.company_list_price = currency.round(template._get_converted_list_price())

    def _get_converted_list_price(self):
        """Main Sales Price converted to the currency of the active company."""
        self.ensure_one()
        if not self.env['product.pricelist']._has_company_price_rate(self.currency_id):
            return 0.0
        return self.currency_id._convert(
            self.list_price, self.env.company.currency_id, self.env.company,
            fields.Date.context_today(self), round=False)

    def _inverse_company_list_price(self):
        company = self.env.company
        currency = company.currency_id
        pricelist = self.env['product.pricelist']._get_company_price_pricelist()
        # Read every new price first: writing a rule drops the cached values.
        new_prices = [(template, template.company_list_price) for template in self]
        for template, price in new_prices:
            if not template.has_company_price:
                template.list_price = price
                continue
            rule = template._get_company_price_rule(pricelist)
            old_price = rule.fixed_price if rule else template._get_converted_list_price()
            if currency.compare_amounts(price, old_price) == 0:
                continue
            if currency.is_zero(price):
                rule.unlink()
            elif rule:
                rule.fixed_price = price
            elif not pricelist:
                raise UserError(_(
                    "There is no pricelist in %(currency)s for %(company)s. "
                    "Create one before setting a price for this company.",
                    currency=currency.name, company=company.name))
            else:
                self.env['product.pricelist.item'].sudo().create({
                    'pricelist_id': pricelist.id,
                    'applied_on': '1_product',
                    'product_tmpl_id': template.id,
                    'compute_price': 'fixed',
                    'fixed_price': price,
                })
            template._message_log(body=_(
                "Sales Price for %(company)s: %(old)s → %(new)s",
                company=company.name,
                old=formatLang(self.env, old_price, currency_obj=currency),
                new=(formatLang(self.env, price, currency_obj=currency)
                     if not currency.is_zero(price) else _("converted price"))))
        self.invalidate_recordset(['company_list_price'])

    def _get_company_price_rule(self, pricelist):
        """Plain fixed price of this product (no minimum quantity, no dates)."""
        self.ensure_one()
        if not pricelist:
            return self.env['product.pricelist.item'].sudo()
        return self.env['product.pricelist.item'].sudo().search([
            ('pricelist_id', '=', pricelist.id),
            ('applied_on', '=', '1_product'),
            ('product_tmpl_id', '=', self.id),
            ('compute_price', '=', 'fixed'),
            ('min_quantity', '<=', 1),
            ('date_start', '=', False),
            ('date_end', '=', False),
        ], limit=1)


class ProductPricelist(models.Model):
    _inherit = 'product.pricelist'

    @api.model
    def _get_company_price_pricelist(self):
        """Pricelist holding the prices of the active company: its first own
        pricelist in its own currency, else the one of its parent company."""
        company = self.env.company.sudo()
        currency = company.currency_id
        while company:
            pricelist = self.sudo().search([
                ('company_id', '=', company.id),
                ('currency_id', '=', currency.id),
            ], limit=1)
            if pricelist:
                return pricelist
            company = company.parent_id
        return self.sudo().browse()

    @api.model
    def _has_company_price_rate(self, main_currency):
        """Whether the active company can convert the main Sales Price. Without
        any rate Odoo converts 1 to 1: 265,000 FBu would become $265,000."""
        company = self.env.company.sudo()
        return bool(self.env['res.currency.rate'].sudo().search_count([
            ('currency_id', 'in', (main_currency | company.currency_id).ids),
            ('company_id', 'in', [False, company.root_id.id]),
        ], limit=1))

    @api.model
    def _get_company_price(self, price, rule_id, main_currency):
        """Price to show from the result of a pricelist computation. A fixed
        price is kept as set. Any other price comes from the main Sales Price:
        it is rounded, and it is 0 when there is no exchange rate."""
        rule = self.env['product.pricelist.item'].sudo().browse(rule_id)
        if rule and rule.compute_price == 'fixed':
            return price
        if not self._has_company_price_rate(main_currency):
            return 0.0
        return self.env.company.currency_id.round(price)
