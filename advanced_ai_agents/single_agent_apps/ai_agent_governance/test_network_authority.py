import unittest

from ai_agent_governance import Action, Decision, NetworkPolicy


class NetworkAuthorityTests(unittest.TestCase):
    def test_query_and_fragment_cannot_supply_an_allowed_hostname(self):
        policy = NetworkPolicy(["example.com"])
        for url in (
            "https://untrusted.test?next=.example.com",
            "https://untrusted.test#.example.com",
            "https://api.example.com@untrusted.test",
        ):
            with self.subTest(url=url):
                self.assertEqual(policy.evaluate(Action("fetch", kwargs={"url": url})).decision, Decision.DENY)

    def test_valid_hosts_keep_ports_case_and_subdomains(self):
        policy = NetworkPolicy(["EXAMPLE.COM"])
        for url in (
            "https://api.example.com:443/path", "https://EXAMPLE.COM/path",
            "https://example.com./path", "example.com:443",
        ):
            with self.subTest(url=url):
                self.assertEqual(policy.evaluate(Action("fetch", kwargs={"url": url})).decision, Decision.ALLOW)

    def test_malformed_and_suffix_lookalike_hosts_are_denied(self):
        policy = NetworkPolicy(["example.com"])
        for url in ("https://[broken", "https://notexample.com", "https:///example.com"):
            with self.subTest(url=url):
                self.assertEqual(policy.evaluate(Action("fetch", kwargs={"url": url})).decision, Decision.DENY)


if __name__ == "__main__":
    unittest.main()
