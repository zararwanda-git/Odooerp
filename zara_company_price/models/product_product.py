# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ProductProduct(models.Model):
    _inherit = 'product.product'

    company_lst_price = fields.Float(
        'Company Variant Price', min_display_digits='Product Price',
        compute='_compute_company_lst_price',
        help="Sales Price of the variant in the currency of the active company.")

    @api.depends('lst_price', 'product_tmpl_id.pricelist_rule_ids.fixed_price')
    @api.depends_context('company')
    def _compute_company_lst_price(self):
        currency = self.env.company.currency_id
        others = self.filtered(lambda p: p.has_company_price and p._origin)
        for product in self - others:
            product.company_lst_price = product.lst_price
        if not others:
            return
        pricelist = self.env['product.pricelist']._get_company_price_pricelist()
        prices = pricelist._compute_price_rule(others._origin.sudo(), 1.0, currency=currency)
        for product in others:
            price, rule_id = prices[product._origin.id]
            product.company_lst_price = price if rule_id else currency.round(price)
