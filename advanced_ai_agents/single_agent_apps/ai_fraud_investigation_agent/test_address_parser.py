import unittest
from address_parser import parse_address


class AddressParserTests(unittest.TestCase):
    def test_abbreviations_and_compass_punctuation_match_full_names(self):
        expected = {'house':'123', 'direction':'N', 'street':'MAIN', 'suffix':'ST'}
        for address in ('123 North Main Street', '123 N Main St', '123 N. Main St.', '123 n main st'):
            with self.subTest(address=address):
                self.assertEqual(parse_address(address), expected)

    def test_unit_information_does_not_enter_the_parcel_prefix(self):
        for address in ('123 N Main St Apt 4', '123 N Main Street Suite 2', '123 N Main St, Chicago, IL'):
            parts = parse_address(address)
            self.assertEqual(' '.join(parts[k] for k in ('house','direction','street','suffix')), '123 N MAIN ST')

    def test_suffix_words_at_the_start_remain_part_of_the_street_name(self):
        self.assertEqual(parse_address('123 St Charles Rd')['street'], 'ST CHARLES')
        self.assertEqual(parse_address('123 St Charles Rd')['suffix'], 'RD')
        self.assertEqual(parse_address('10 Avenue A')['street'], 'AVENUE A')

    def test_other_common_suffixes_and_empty_inputs(self):
        self.assertEqual(parse_address('42 Southwest Oak Boulevard #7'),
                         {'house':'42','direction':'SW','street':'OAK','suffix':'BLVD'})
        self.assertEqual(parse_address(''), {})
        self.assertNotIn('house', parse_address('Main Street'))


if __name__ == '__main__':
    unittest.main()
