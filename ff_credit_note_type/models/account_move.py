from collections import defaultdict

from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    ff_credit_note_type = fields.Selection(
        selection=[
            ('price_discount', 'Price Discount'),
            ('product_return', 'Product Return'),
        ],
        string='Credit Note Type',
        default='price_discount',
        index=True,
        copy=False,
        help=(
            'For a credit note linked to an original invoice, the type is inferred '
            'from its product lines: changed product quantities mean Product Return; '
            'unchanged quantities with a changed untaxed amount mean Price Discount. '
            'Other credit notes can be classified manually.'
        ),
    )

    @api.model_create_multi
    def create(self, vals_list):
        """Classify documents generated from completed stock returns."""
        for vals in vals_list:
            if (
                vals.get('move_type') in ('out_refund', 'in_refund')
                and vals.get('sab_created_from_stock_return')
            ):
                vals.setdefault('ff_credit_note_type', 'product_return')
        moves = super().create(vals_list)
        moves._ff_refresh_credit_note_type()
        return moves

    def write(self, vals):
        result = super().write(vals)
        if not self.env.context.get('ff_skip_credit_note_type_refresh') and {
            'move_type', 'reversed_entry_id', 'invoice_line_ids',
        }.intersection(vals):
            self._ff_refresh_credit_note_type()
        return result

    @api.onchange('move_type', 'reversed_entry_id', 'invoice_line_ids')
    def _onchange_ff_credit_note_type(self):
        for move in self:
            inferred_type = move._ff_infer_credit_note_type()
            if inferred_type:
                move.ff_credit_note_type = inferred_type

    def action_post(self):
        self._ff_refresh_credit_note_type()
        return super().action_post()

    def _ff_refresh_credit_note_type(self):
        for move in self.filtered(
            lambda record: record.state == 'draft'
            and record.move_type in ('out_refund', 'in_refund')
            and record.reversed_entry_id
        ):
            inferred_type = move._ff_infer_credit_note_type()
            if inferred_type and move.ff_credit_note_type != inferred_type:
                move.with_context(ff_skip_credit_note_type_refresh=True).write({
                    'ff_credit_note_type': inferred_type,
                })

    def _ff_infer_credit_note_type(self):
        """Infer return vs. discount from product quantity and subtotal changes."""
        self.ensure_one()
        original = self.reversed_entry_id
        expected_original_type = {
            'out_refund': 'out_invoice',
            'in_refund': 'in_invoice',
        }.get(self.move_type)
        if (
            not expected_original_type
            or not original
            or original.move_type != expected_original_type
        ):
            return False

        def product_lines(move):
            return move.invoice_line_ids.filtered(
                lambda line: line.product_id
                and line.display_type in (False, 'product')
            )

        original_lines = product_lines(original)
        credit_lines = product_lines(self)
        if not original_lines and not credit_lines:
            return False

        quantities = defaultdict(float)
        subtotals = defaultdict(float)
        products = {}
        for move, lines, sign in (
            (original, original_lines, 1),
            (self, credit_lines, -1),
        ):
            for line in lines:
                product = line.product_id
                product_uom = product.uom_id
                line_uom = line.product_uom_id or product_uom
                quantity = line_uom._compute_quantity(
                    abs(line.quantity), product_uom, round=False
                )
                quantities[product.id] += sign * quantity
                subtotals[product.id] += sign * abs(line.price_subtotal)
                products[product.id] = product

        if any(
            product.type != 'service'
            and not product.uom_id.is_zero(quantities[product_id])
            for product_id, product in products.items()
        ):
            return 'product_return'

        currency = self.currency_id or original.currency_id
        if any(
            currency.compare_amounts(subtotals[product_id], 0.0)
            for product_id in products
        ):
            return 'price_discount'
        return False


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    _FF_CLASSIFICATION_FIELDS = {
        'move_id', 'product_id', 'product_uom_id', 'quantity', 'price_unit',
        'discount', 'purchase_line_id', 'sale_line_ids',
    }

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.mapped('move_id')._ff_refresh_credit_note_type()
        return lines

    def write(self, vals):
        moves = self.mapped('move_id')
        result = super().write(vals)
        if self._FF_CLASSIFICATION_FIELDS.intersection(vals):
            (moves | self.mapped('move_id'))._ff_refresh_credit_note_type()
        return result

    def unlink(self):
        moves = self.mapped('move_id')
        result = super().unlink()
        moves._ff_refresh_credit_note_type()
        return result
