from io import BytesIO
import unittest

from ai_financial_coach_agent import parse_csv_transactions, validate_csv_format


class TransactionCsvTests(unittest.TestCase):
    def test_valid_currency_and_refunds_preserve_totals(self):
        content = b'Date,Category,Amount\n2026-01-01, Food ,"$1,200.50"\n2026-01-02,Food,-20.50\n'
        result = parse_csv_transactions(content)
        self.assertEqual(len(result['transactions']), 2)
        self.assertEqual(result['category_totals'], [{'Category': 'Food', 'Amount': 1180.0}])
        file = BytesIO(content)
        self.assertTrue(validate_csv_format(file)[0])
        self.assertEqual(file.tell(), 0)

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
