import unittest

from itinerary_days import parse_itinerary_days


class ItineraryDayTests(unittest.TestCase):
    def test_inline_references_do_not_create_or_truncate_events(self):
        text = (
            "Day 1: Arrival\nBuy tickets for Day 2 before dinner.\n"
            "Day 2: Museum\nThe same route as Day 1 is available."
        )
        self.assertEqual(parse_itinerary_days(text), [
            (1, "Arrival\nBuy tickets for Day 2 before dinner."),
            (2, "Museum\nThe same route as Day 1 is available."),
        ])

    def test_markdown_headings_case_and_windows_newlines(self):
        self.assertEqual(parse_itinerary_days(
            "Trip overview\r\n## **Day 1**: Arrival\r\nCheck in.\r\n"
            "### day 2 — Museum\r\nExplore."
        ), [(1, "Arrival\r\nCheck in."), (2, "Museum\r\nExplore.")])

    def test_heading_only_lines_and_explicit_day_offsets_are_preserved(self):
        self.assertEqual(parse_itinerary_days(
            "Day 1\nArrival\n\nDay 3: Departure"
        ), [(1, "Arrival"), (3, "Departure")])

    def test_unstructured_prose_keeps_the_existing_single_event_fallback(self):
        for text in ["On Day 2 visit the museum.", "A day in the city.", "Day 0: Not a trip day", ""]:
            with self.subTest(text=text):
                self.assertEqual(parse_itinerary_days(text), [])

    def test_bullet_and_numbered_day_headings(self):
        for first, second in [('- ', '- '), ('* ', '* '), ('+ ', '+ '), ('1. ', '2. '), ('1) ', '2) ')]:
            with self.subTest(marker=first):
                self.assertEqual(parse_itinerary_days(
                    first + 'Day 1: Arrival\nCheck in.\n' + second + 'Day 2: Museum\nExplore.'
                ), [(1, 'Arrival\nCheck in.'), (2, 'Museum\nExplore.')])

    def test_bold_list_heading_titles_do_not_keep_the_closing_marker(self):
        self.assertEqual(parse_itinerary_days(
            '   - **Day 1: Arrival**\r\nCheck in.\r\n   - __Day 2: Museum__\r\nExplore.'
        ), [(1, 'Arrival\r\nCheck in.'), (2, 'Museum\r\nExplore.')])
        self.assertEqual(parse_itinerary_days('**Day 1**: **Arrival**'), [(1, '**Arrival**')])


if __name__ == "__main__":
    unittest.main()
