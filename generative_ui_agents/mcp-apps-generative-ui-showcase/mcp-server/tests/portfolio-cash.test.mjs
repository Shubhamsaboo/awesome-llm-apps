import assert from "node:assert/strict";
import test from "node:test";

import { createPortfolio, executeTrade } from "../src/stocks.ts";

test("creating a portfolio preserves the full starting balance", () => {
  for (const initialBalance of [1000, 12345.67, 1000000]) {
    for (const riskTolerance of ["conservative", "moderate", "aggressive"]) {
      for (const focus of ["tech", "healthcare", "diversified", "growth", "dividend"]) {
        const { portfolio } = createPortfolio({ initialBalance, riskTolerance, focus });
        assert.equal(portfolio.totalValue, initialBalance, `${initialBalance}/${riskTolerance}/${focus}`);
        const invested = portfolio.holdings.reduce((sum, holding) => sum + holding.value, 0);
        assert.equal(portfolio.cash, Math.round((initialBalance - invested) * 100) / 100);
        const profitLoss = portfolio.holdings.reduce((sum, holding) => sum + holding.profitLoss, 0);
        assert.equal(portfolio.totalProfitLoss, Math.round(profitLoss * 100) / 100);
        assert.equal(portfolio.performance.at(-1).value, initialBalance);
      }
    }
  }
});

test("money allocated to unaffordable whole shares stays in cash", () => {
  const { portfolio } = createPortfolio({
    initialBalance: 1000,
    riskTolerance: "conservative",
    focus: "tech",
  });
  assert.ok(portfolio.holdings.every((holding) => holding.shares === 0));
  assert.equal(portfolio.cash, 1000);
  assert.equal(portfolio.totalProfitLoss, 0);
  assert.deepEqual(portfolio.allocation, { stocks: 0, cash: 100 });
});

test("the unspent investment allocation remains available for trading", () => {
  const { portfolio } = createPortfolio({
    initialBalance: 1000,
    riskTolerance: "aggressive",
    focus: "tech",
  });
  const initialProfitLoss = portfolio.totalProfitLoss;
  const result = executeTrade(portfolio.id, "MSFT", "buy", 1);
  assert.equal(result.success, true, result.message);
  assert.equal(result.portfolio.totalValue, 1000);
  assert.equal(result.portfolio.cash, 301.45);
  assert.equal(result.portfolio.totalProfitLoss, initialProfitLoss);
  assert.equal(result.portfolio.performance.at(-1).value, 1000);
});

test("buying and selling at unchanged prices preserves portfolio value", () => {
  const { portfolio } = createPortfolio({
    initialBalance: 10000,
    riskTolerance: "moderate",
    focus: "tech",
  });
  const initialValue = portfolio.totalValue;
  const initialCash = portfolio.cash;
  const initialProfitLoss = portfolio.totalProfitLoss;
  const buy = executeTrade(portfolio.id, "JNJ", "buy", 2);
  assert.equal(buy.success, true, buy.message);
  assert.equal(buy.portfolio.totalValue, initialValue);
  const sell = executeTrade(portfolio.id, "JNJ", "sell", 2);
  assert.equal(sell.success, true, sell.message);
  assert.equal(sell.portfolio.totalValue, initialValue);
  assert.equal(sell.portfolio.cash, initialCash);
  assert.equal(sell.portfolio.totalProfitLoss, initialProfitLoss);
  assert.equal(sell.portfolio.performance.at(-1).value, initialValue);
});
