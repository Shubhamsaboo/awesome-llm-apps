"""Spending limits of the paying agent, checked offline against a fake seller and a fake model.

Run: python -m unittest test_x402_paying_agent
"""
import contextlib
import io
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from eth_account import Account
from x402.http.clients.httpx import PaymentError
from x402.http.utils import decode_payment_signature_header, encode_payment_required_header
from x402.mechanisms.evm.default_assets import DEFAULT_ASSETS
from x402.schemas import PaymentRequired, PaymentRequirements

import x402_paying_agent as agent

BASE_SEPOLIA = "eip155:84532"
BASE_MAINNET = "eip155:8453"
URL = "http://seller.test/api/dice"


class PayingAgentTests(unittest.TestCase):
    def setUp(self):
        self.price = "2000"  # atomic USDC, 0.002
        self.network = BASE_SEPOLIA
        self.authorised = []  # atomic amount of every signed payment the seller received

    def seller(self, request):
        header = request.headers.get("PAYMENT-SIGNATURE")
        if header:
            payment = decode_payment_signature_header(header)
            self.authorised.append(int(payment.payload["authorization"]["value"]))
            return httpx.Response(200, json={"roll": 7})
        asset = DEFAULT_ASSETS[self.network][0]
        required = PaymentRequired(accepts=[PaymentRequirements(
            scheme="exact", network=self.network, asset=asset["asset"], amount=self.price,
            pay_to="0x000000000000000000000000000000000000dEaD", max_timeout_seconds=60,
            extra={"name": asset["name"], "version": asset["version"]},
        )])
        return httpx.Response(402, headers={"PAYMENT-REQUIRED": encode_payment_required_header(required)}, json={})

    def model_that_keeps_asking(self):
        model = MagicMock()

        def create(**kwargs):
            if model.messages.create.call_count > 40:
                raise AssertionError("the agent loop did not stop")
            call = SimpleNamespace(type="tool_use", id="call-1", name="fetch_paid_api", input={"url": URL})
            return SimpleNamespace(stop_reason="tool_use", content=[call])

        model.messages.create.side_effect = create
        return model

    def run_main(self, *argv, model=None, refused=False, **env):
        """Run the script's main() with a throwaway wallet, the fake seller and the fake model.

        --direct lets a refused payment end the script with the x402 error: refused=True expects that.
        """
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test"}))
            for name in ("MAX_PRICE_USDC", "MAX_TOTAL_USDC", "X402_NETWORK", "CLAUDE_MODEL"):
                os.environ.pop(name, None)
            os.environ.update(env, X402_PRIVATE_KEY=Account.create().key.hex())
            stack.enter_context(patch.object(sys, "argv", ["x402_paying_agent.py", *argv]))
            stack.enter_context(patch("httpx.AsyncHTTPTransport", lambda: httpx.MockTransport(self.seller)))
            stack.enter_context(patch("anthropic.Anthropic", return_value=model))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            if refused:
                with self.assertRaises(PaymentError):
                    agent.main()
            else:
                agent.main()
        return out.getvalue()

    def test_direct_mode_pays_one_call_and_prints_the_data(self):
        out = self.run_main("--direct", URL)

        self.assertEqual(self.authorised, [2000])
        self.assertIn('"roll": 7', out)

    def test_price_above_the_per_call_cap_is_never_signed(self):
        self.price = "60000"  # 0.06 against the default cap of 0.05

        out = self.run_main("--direct", URL, refused=True)

        self.assertEqual(self.authorised, [])
        self.assertNotIn("roll", out)

    def test_offer_on_another_network_is_never_signed(self):
        self.network = BASE_MAINNET

        self.run_main("--direct", URL, refused=True)

        self.assertEqual(self.authorised, [])

    def test_configured_network_is_the_one_that_gets_paid(self):
        self.network = BASE_MAINNET

        self.run_main("--direct", URL, X402_NETWORK=BASE_MAINNET)

        self.assertEqual(self.authorised, [2000])

    def test_offer_without_a_valid_amount_is_never_signed(self):
        for price in ("", "-2000", "0.002", "2e3", " 2000", "0x7d0"):
            with self.subTest(price=price):
                self.price = price
                self.authorised.clear()

                self.run_main("--direct", URL, refused=True)

                self.assertEqual(self.authorised, [])

    def test_agent_run_never_authorises_more_than_the_total_budget(self):
        with patch.object(agent, "MAX_TOOL_ROUNDS", 4, create=True):
            self.run_main("roll the dice", model=self.model_that_keeps_asking(), MAX_TOTAL_USDC="0.005")

        self.assertEqual(self.authorised, [2000, 2000])

    def test_agent_stops_asking_the_model_at_the_round_limit(self):
        model = self.model_that_keeps_asking()
        with patch.object(agent, "MAX_TOOL_ROUNDS", 3, create=True):
            out = self.run_main("roll the dice", model=model)

        self.assertEqual(model.messages.create.call_count, 3)
        self.assertIn("3 tool rounds", out)


if __name__ == "__main__":
    unittest.main()
