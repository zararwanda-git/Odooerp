# -*- coding: utf-8 -*-
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompanyPrice(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.main_currency = cls.env['res.company']._get_main_company().currency_id
        cls.other_currency = cls.env['res.currency'].with_context(active_test=False).search(
            [('id', '!=', cls.main_currency.id), ('name', 'in', ('USD', 'EUR'))], limit=1)
        cls.other_currency.active = True
        cls.home = cls.env['res.company'].create({
            'name': 'Same currency', 'currency_id': cls.main_currency.id})
        cls.shop = cls.env['res.company'].create({
            'name': 'Shop', 'currency_id': cls.other_currency.id})
        cls.branch = cls.env['res.company'].create({
            'name': 'Shop branch', 'parent_id': cls.shop.id})
        cls.env.user.company_ids |= cls.home | cls.shop | cls.branch
        # 100 of the main currency = 1 of the shop currency
        cls.env['res.currency.rate'].create({
            'name': '2020-01-01', 'currency_id': cls.main_currency.id,
            'company_id': cls.shop.id, 'rate': 100.0})
        cls.env['product.pricelist'].with_context(active_test=False).search(
            [('company_id', 'in', (cls.shop | cls.branch).ids)]).unlink()
        cls.pricelist = cls.env['product.pricelist'].create({
            'name': 'Shop', 'company_id': cls.shop.id, 'currency_id': cls.other_currency.id})
        cls.product = cls.env['product.template'].create({
            'name': 'Shared', 'list_price': 5000.0, 'company_id': False})

    def test_same_currency_uses_main_price(self):
        product = self.product.with_company(self.home)
        self.assertFalse(product.has_company_price)
        self.assertEqual(product.company_list_price, 5000.0)
        product.company_list_price = 6000.0
        self.assertEqual(self.product.list_price, 6000.0)

    def test_converted_then_fixed(self):
        product = self.product.with_company(self.shop)
        self.assertTrue(product.has_company_price)
        self.assertEqual(product.company_price_currency_id, self.other_currency)
        self.assertAlmostEqual(product.company_list_price, 50.0)
        self.assertAlmostEqual(product.product_variant_id.company_lst_price, 50.0)

        product.company_list_price = 23.0
        self.assertEqual(self.product.list_price, 5000.0, "main price must not change")
        self.assertEqual(self.pricelist.item_ids.fixed_price, 23.0)
        self.assertEqual(product.company_list_price, 23.0)
        self.assertEqual(product.product_variant_id.company_lst_price, 23.0)
        self.assertEqual(self.product.with_company(self.home).company_list_price, 5000.0)
        self.assertEqual(self.pricelist._get_product_price(self.product, 1.0), 23.0)

        product.company_list_price = 24.0
        self.assertEqual(len(self.pricelist.item_ids), 1)
        product.company_list_price = 0
        self.assertFalse(self.pricelist.item_ids)
        self.assertAlmostEqual(product.company_list_price, 50.0)

    def test_converted_price_is_rounded(self):
        self.product.list_price = 5033.33
        product = self.product.with_company(self.shop)
        self.assertEqual(product.company_list_price, 50.33)
        self.assertEqual(product.product_variant_id.company_lst_price, 50.33)

    def test_without_rate_is_never_converted_one_to_one(self):
        self.env['res.currency.rate'].search([
            ('currency_id', 'in', (self.main_currency | self.other_currency).ids),
            ('company_id', 'in', [False, self.shop.id])]).unlink()
        view = 'product.product_template_only_form_view'
        for company in self.shop | self.branch:
            product = self.product.with_company(company)
            self.assertEqual(product.company_list_price, 0.0)
            self.assertEqual(product.product_variant_id.company_lst_price, 0.0)
        product = self.product.with_company(self.shop)
        with Form(product, view) as form:
            form.name = 'Renamed'
        with Form(self.env['product.template'].with_company(self.shop), view) as form:
            form.name = 'New'
        self.assertFalse(self.pricelist.item_ids)
        # A rule based on the main price needs a rate too
        rule = self.env['product.pricelist.item'].create({
            'pricelist_id': self.pricelist.id, 'applied_on': '3_global',
            'compute_price': 'percentage', 'percent_price': 10})
        self.env.invalidate_all()
        self.assertEqual(product.company_list_price, 0.0)
        rule.unlink()
        # A price entered for the company is shown, the main price stays
        with Form(product, view) as form:
            form.company_list_price = 23.0
        self.assertEqual(product.company_list_price, 23.0)
        self.assertEqual(product.product_variant_id.company_lst_price, 23.0)
        self.assertEqual(self.product.with_company(self.home).company_list_price, 5000.0)
        product.company_list_price = 0
        self.assertEqual(product.company_list_price, 0.0)

    def test_branch_uses_parent_pricelist(self):
        self.product.with_company(self.shop).company_list_price = 23.0
        self.assertEqual(self.product.with_company(self.branch).company_list_price, 23.0)

    def test_form(self):
        product = self.product.with_company(self.shop)
        view = 'product.product_template_only_form_view'
        with Form(product, view) as form:
            form.company_list_price = 30.0
        self.assertEqual(product.company_list_price, 30.0)
        # Any other change keeps the fixed price
        with Form(product, view) as form:
            form.name = 'Renamed'
            form.taxes_id.clear()
        self.assertEqual(self.pricelist.item_ids.fixed_price, 30.0)
        with Form(self.env['product.template'].with_company(self.shop), view) as form:
            form.name = 'New without price'
        self.assertEqual(len(self.pricelist.item_ids), 1)
        with Form(self.env['product.template'].with_company(self.shop), view) as form:
            form.name = 'New with price'
            form.company_list_price = 12.0
        self.assertEqual(form.record.with_company(self.shop).company_list_price, 12.0)
        with Form(self.product.with_company(self.home), view) as form:
            form.list_price = 7000.0
        self.assertEqual(self.product.list_price, 7000.0)
        self.assertEqual(product.company_list_price, 30.0)

    def test_views_load(self):
        for model, view in [
            ('product.template', 'product.product_template_tree_view'),
            ('product.template', 'product.product_template_kanban_view'),
            ('product.product', 'product.product_product_tree_view'),
            ('product.product', 'product.product_kanban_view'),
            ('product.product', 'product.product_normal_form_view'),
            ('product.template', 'point_of_sale.product_template_view_form_normalized_pos'),
        ]:
            ref = self.env.ref(view)
            arch = self.env[model].get_view(ref.id, ref.type)['arch']
            self.assertIn('company_l', arch)
