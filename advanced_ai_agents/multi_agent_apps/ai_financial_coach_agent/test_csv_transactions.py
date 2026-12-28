from io import BytesIO
import unittest

from ai_financial_coach_agent import parse_csv_transactions, validate_csv_format


class TransactionCsvTests(unittest.TestCase):
    def test_compact_dates_are_calendar_dates_not_epoch_offsets(self):
        content = b'Date,Category,Amount\n20240229,Food,10\n20240301,Food,20\n'
        result = parse_csv_transactions(content)
        self.assertEqual(
            [row['Date'] for row in result['transactions']],
            ['2024-02-29', '2024-03-01'],
        )

    def test_invalid_compact_date_fails_upload_validation(self):
        file = BytesIO(b'Date,Category,Amount\n20230229,Food,10\n')
        self.assertFalse(validate_csv_format(file)[0])
        self.assertEqual(file.tell(), 0)

    def test_valid_currency_and_refunds_preserve_totals(self):
        content = b'Date,Category,Amount\n2026-01-01, Food ,"$1,200.50"\n2026-01-02,Food,-20.50\n'
        result = parse_csv_transactions(content)
        self.assertEqual(len(result['transactions']), 2)
        self.assertEqual(result['category_totals'], [{'Category': 'Food', 'Amount': 1180.0}])
        file = BytesIO(content)
        self.assertTrue(validate_csv_format(file)[0])
        self.assertEqual(file.tell(), 0)

    def test_misplaced_separators_do_not_change_the_transaction_value(self):
        for amount in ('12,50', '1,23.45', '1.2,34', '1$25', '$$25'):
            with self.subTest(amount=amount):
                content = f'Date,Category,Amount\n2026-01-01,Food,"{amount}"\n'.encode()
                with self.assertRaises(ValueError):
                    parse_csv_transactions(content)
                file = BytesIO(content)
                self.assertFalse(validate_csv_format(file)[0])
                self.assertEqual(file.tell(), 0)

    def test_grouped_refunds_and_plain_amounts_can_share_a_file(self):
        content = (
            b'Date,Category,Amount\n'
            b'2026-01-01,Travel,"-$1,200.50"\n'
            b'2026-01-02,Travel,"$-1,000.25"\n'
            b'2026-01-03,Travel,2300.75\n'
        )
        result = parse_csv_transactions(content)
        self.assertEqual(result['category_totals'], [{'Category': 'Travel', 'Amount': 100.0}])

    def test_incomplete_or_nonfinite_rows_are_rejected_consistently(self):
        rows = [
            ',Food,10', '2026-01-01,,10', '2026-01-01,   ,10',
            '2026-01-01,Food,', '2026-01-01,Food,NaN',
            '2026-01-01,Food,inf', '2026-01-01,Food,-inf', 'NaT,Food,10',
        ]
        for row in rows:
            with self.subTest(row=row):
                content = ('Date,Category,Amount\n' + row + '\n').encode()
                with self.assertRaises(ValueError):
                    parse_csv_transactions(content)
                file = BytesIO(content)
                self.assertFalse(validate_csv_format(file)[0])
                self.assertEqual(file.tell(), 0)

    def test_empty_csv_has_no_analyzable_transactions(self):
        with self.assertRaisesRegex(ValueError, 'transaction'):
            parse_csv_transactions(b'Date,Category,Amount\n')

    def test_failed_decoding_rewinds_the_upload(self):
        file = BytesIO(b'\xffnot a UTF-8 CSV')
        self.assertFalse(validate_csv_format(file)[0])
        self.assertEqual(file.tell(), 0)


if __name__ == '__main__':
    unittest.main()
