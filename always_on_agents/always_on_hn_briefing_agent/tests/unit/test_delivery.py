"""Offline regression tests for AgentScout's delivery mode selection."""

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

    def check_delivery(self, env, *, provider=None, status=None):
        with patch.dict(os.environ, env, clear=True), \
             patch.object(delivery, "send_gmail", return_value=self.gmail) as gmail, \
             patch.object(delivery, "send_webhook", return_value=self.webhook) as webhook:
            result = delivery.send_brief(self.payload)
        if provider == "gmail":
            self.assertEqual(result, self.gmail)
            gmail.assert_called_once_with(self.payload)
            webhook.assert_not_called()
        elif provider == "webhook":
            self.assertEqual(result, self.webhook)
            webhook.assert_called_once_with(self.payload)
            gmail.assert_not_called()
        else:
            self.assertFalse(result["sent"])
            self.assertFalse(result["configured"])
            self.assertEqual(result["status"], status)
            gmail.assert_not_called()
            webhook.assert_not_called()

    def test_unset_blank_and_auto_keep_the_same_delivery_priority(self):
        for mode in (None, "", " ", "\t", "auto", " AUTO "):
            for available in ("both", "webhook", "none"):
                with self.subTest(mode=mode, available=available):
                    env = dict(self.env) if available == "both" else {}
                    if available == "webhook":
                        env["AGENTSCOUT_WEBHOOK_URL"] = self.env["AGENTSCOUT_WEBHOOK_URL"]
                    if mode is not None:
                        env["AGENTSCOUT_DELIVERY"] = mode
                    if available == "both":
                        self.check_delivery(env, provider="gmail")
                    elif available == "webhook":
                        self.check_delivery(env, provider="webhook")
                    else:
                        self.check_delivery(env, status="skipped_no_delivery")

    def test_unknown_nonempty_modes_never_fall_back(self):
        for mode in ("gmal", "webhok", "off", " gmal "):
            for env in (self.env, {"AGENTSCOUT_WEBHOOK_URL": self.env["AGENTSCOUT_WEBHOOK_URL"]}, {}):
                with self.subTest(mode=mode, providers=len(env)):
                    self.check_delivery(dict(env, AGENTSCOUT_DELIVERY=mode),
                                        status="invalid_delivery_mode")

    def test_explicit_configured_modes_select_only_requested_provider(self):
        for mode in ("gmail", " Gmail "):
            with self.subTest(mode=mode):
                self.check_delivery(dict(self.env, AGENTSCOUT_DELIVERY=mode), provider="gmail")
        for mode in ("webhook", " WEBHOOK "):
            with self.subTest(mode=mode):
                self.check_delivery(dict(self.env, AGENTSCOUT_DELIVERY=mode), provider="webhook")

    def test_explicit_provider_missing_configuration_does_not_fall_back(self):
        with patch.dict(os.environ, {"AGENTSCOUT_DELIVERY": "gmail",
                                     "AGENTSCOUT_WEBHOOK_URL": self.env["AGENTSCOUT_WEBHOOK_URL"]},
                        clear=True), patch.object(delivery, "send_webhook") as webhook:
            result = delivery.send_brief(self.payload)
            self.assertEqual(result["status"], "skipped_missing_gmail_config")
            self.assertFalse(result["sent"])
            webhook.assert_not_called()
        env = {name: "configured" for name in delivery.GMAIL_REQUIRED_ENV}
        env["AGENTSCOUT_DELIVERY"] = "webhook"
        with patch.dict(os.environ, env, clear=True), patch.object(delivery, "send_gmail") as gmail:
            result = delivery.send_brief(self.payload)
            self.assertEqual(result["status"], "skipped_no_webhook")
            self.assertFalse(result["sent"])
            gmail.assert_not_called()


if __name__ == "__main__":
    unittest.main()
