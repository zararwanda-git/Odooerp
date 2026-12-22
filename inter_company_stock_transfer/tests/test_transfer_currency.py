# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestTransferCurrency(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.source = cls.company_data['company']
        cls.foreign = cls._create_company(
            name='Foreign branch',
            currency_id=cls.setup_other_currency('EUR', rates=[]).id)
        cls.same = cls._create_company(name='Same currency branch')
        cls.companies = cls.source | cls.foreign | cls.same
        cls.env.user.company_ids |= cls.companies
        cls.env.user.group_ids |= (
            cls.env.ref('stock.group_stock_manager')
            | cls.env.ref('inter_company_stock_transfer.group_inter_company_transfer_manager'))
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.companies.ids))

        def account(code, name, account_type):
            rec = cls.env['account.account'].create({
                'name': name, 'code': code, 'account_type': account_type,
                'company_ids': [(6, 0, cls.source.ids)]})
            for company in cls.companies - cls.source:
                rec.with_company(company).code = code
            rec.company_ids = cls.companies
            return rec

        cls.clearing = account('199901', 'Inter-Company Stocks', 'asset_current')
        cls.valuation = account('199902', 'Stock Valuation', 'asset_current')
        cls.category = cls.env['product.category'].create({'name': 'Beer'})
        for company in cls.companies:
            journal = cls.env['account.journal'].with_company(company).create({
                'name': 'Stock', 'code': 'STKX', 'type': 'general', 'company_id': company.id})
            cls.category.with_company(company).write({
                'property_cost_method': 'standard',
                'property_valuation': 'periodic',
                'property_stock_valuation_account_id': cls.valuation.id,
                'property_stock_journal': journal.id,
            })
        cls.product = cls.env['product.product'].create({
            'name': 'Crate', 'type': 'consu', 'is_storable': True, 'categ_id': cls.category.id})
        cls.product.with_company(cls.source).standard_price = 48000.0
        cls.warehouses = {
            company: cls.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
            for company in cls.companies}
        cls.env['stock.quant'].with_company(cls.source)._update_available_quantity(
            cls.product, cls.warehouses[cls.source].lot_stock_id, 50)

    def _transfer(self, destination):
        return self.env['inter.company.transfer'].with_company(self.source).create({
            'source_company_id': self.source.id,
            'destination_company_id': destination.id,
            'source_warehouse_id': self.warehouses[self.source].id,
            'destination_warehouse_id': self.warehouses[destination].id,
            'source_location_id': self.warehouses[self.source].lot_stock_id.id,
            'destination_location_id': self.warehouses[destination].lot_stock_id.id,
            'interbranch_account_id': self.clearing.id,
            'line_ids': [(0, 0, {
                'product_id': self.product.id, 'quantity': 10,
                'product_uom_id': self.product.uom_id.id})],
        })

    def test_no_rate_is_blocked(self):
        transfer = self._transfer(self.foreign)
        with self.assertRaisesRegex(UserError, 'No exchange rate'):
            transfer.action_confirm()
        self.assertEqual(transfer.state, 'draft')

    def test_value_is_converted(self):
        # In the receiving company: 1 EUR = 1500 of the source currency
        self.env['res.currency.rate'].create({
            'name': '2020-01-01', 'rate': 1500.0,
            'currency_id': self.source.currency_id.id, 'company_id': self.foreign.id})
        transfer = self._transfer(self.foreign)
        transfer.action_confirm()
        self.assertEqual(transfer.state, 'received')
        self.assertEqual(transfer.source_move_id.amount_total, 480000.0)
        self.assertEqual(transfer.destination_move_id.amount_total, 320.0)
        self.assertEqual(transfer.destination_move_id.company_id, self.foreign)
        self.assertAlmostEqual(self.product.with_company(self.foreign).standard_price, 32.0)
        self.assertAlmostEqual(self.product.with_company(self.source).standard_price, 48000.0)
        self.assertAlmostEqual(transfer.destination_picking_id.move_ids.value, 320.0)

    def test_same_currency_unchanged(self):
        transfer = self._transfer(self.same)
        transfer.action_confirm()
        self.assertEqual(transfer.state, 'received')
        self.assertEqual(transfer.source_move_id.amount_total, 480000.0)
        self.assertEqual(transfer.destination_move_id.amount_total, 480000.0)
        self.assertAlmostEqual(self.product.with_company(self.same).standard_price, 48000.0)

    def test_each_company_has_its_own_clearing_account(self):
        def clearing(company):
            return self.env['account.account'].with_company(company).create({
                'name': 'Own clearing', 'code': '199950', 'account_type': 'asset_current',
                'company_ids': [(6, 0, company.ids)]})
        self.env['res.currency.rate'].create({
            'name': '2020-01-01', 'rate': 1500.0,
            'currency_id': self.source.currency_id.id, 'company_id': self.foreign.id})
        source_account, foreign_account = clearing(self.source), clearing(self.foreign)
        transfer = self._transfer(self.foreign)
        transfer.interbranch_account_id = source_account
        with self.assertRaisesRegex(UserError, 'Inter-Company Stocks Account'):
            transfer.action_confirm()

        self.foreign.with_company(self.foreign).interbranch_account_id = foreign_account
        transfer.action_confirm()
        self.assertEqual(transfer.state, 'received')
        self.assertIn(source_account, transfer.source_move_id.line_ids.account_id)
        self.assertIn(foreign_account, transfer.destination_move_id.line_ids.account_id)
        self.assertEqual(transfer.destination_move_id.amount_total, 320.0)
