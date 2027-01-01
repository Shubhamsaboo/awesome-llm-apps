"""Regression tests for AgentScout's provider selection (no network)."""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "agentscout_delivery_under_test", Path(__file__).resolve().parents[2] / "delivery.py"
)
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)


class DeliveryModeTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"subject": "brief", "text": "brief", "html": "<p>brief</p>"}
        self.env = {name: "configured" for name in delivery.GMAIL_REQUIRED_ENV}
        self.env["AGENTSCOUT_WEBHOOK_URL"] = "https://example.invalid/webhook"
        self.gmail = {"provider": "gmail", "sent": True}
        self.webhook = {"provider": "webhook", "sent": True}

    def check_delivery(self, env, expected_provider=None, expected_status=None):
        with patch.dict(os.environ, env, clear=True), \
             patch.object(delivery, "send_gmail", return_value=self.gmail) as gmail, \
             patch.object(delivery, "send_webhook", return_value=self.webhook) as webhook:
            result = delivery.send_brief(self.payload)
        if expected_provider == "gmail":
            self.assertEqual(result, self.gmail)
            gmail.assert_called_once_with(self.payload)
            webhook.assert_not_called()
        elif expected_provider == "webhook":
            self.assertEqual(result, self.webhook)
            webhook.assert_called_once_with(self.payload)
            gmail.assert_not_called()
        else:
            self.assertFalse(result["sent"])
            self.assertFalse(result["configured"])
            self.assertEqual(result["status"], expected_status)
            gmail.assert_not_called()
            webhook.assert_not_called()

    def test_unknown_modes_never_fall_back_to_delivery(self):
        for mode in ("gmal", "webhok", "off", "", " "):
            with self.subTest(mode=mode):
                self.check_delivery(dict(self.env, AGENTSCOUT_DELIVERY=mode),
                                    expected_status="invalid_delivery_mode")

    def test_explicit_provider_overrides_other_configured_provider(self):
        self.check_delivery(dict(self.env, AGENTSCOUT_DELIVERY="gmail"), "gmail")
        self.check_delivery(dict(self.env, AGENTSCOUT_DELIVERY=" WEBHOOK "), "webhook")

    def test_auto_prefers_gmail_then_webhook(self):
        for mode in (None, "auto"):
            with self.subTest(mode=mode):
                env = dict(self.env)
                if mode is not None:
                    env["AGENTSCOUT_DELIVERY"] = mode
                self.check_delivery(env, "gmail")
                env.pop("AGENTSCOUT_GMAIL_REFRESH_TOKEN")
                self.check_delivery(env, "webhook")

    def test_unconfigured_auto_skips_delivery(self):
        self.check_delivery({}, expected_status="skipped_no_delivery")


if __name__ == "__main__":
    unittest.main()
