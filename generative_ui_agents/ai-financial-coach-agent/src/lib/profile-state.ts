import { AgentState, DEFAULT_FINANCIAL_DATA, FinancialData } from "./types";

function sameProfile(previous: FinancialData, next: FinancialData): boolean {
  const expenses = Object.entries(previous.manual_expenses);
  return (
    previous.monthly_income === next.monthly_income &&
    previous.dependants === next.dependants &&
    expenses.length === Object.keys(next.manual_expenses).length &&
    expenses.every(([category, amount]) => next.manual_expenses[category] === amount) &&
    previous.debts.length === next.debts.length &&
    previous.debts.every((debt, index) => {
      const updated = next.debts[index];
      return (
        debt.name === updated.name &&
        debt.amount === updated.amount &&
        debt.interest_rate === updated.interest_rate &&
        (debt.min_payment ?? null) === (updated.min_payment ?? null)
      );
    })
  );
}

export function updateFinancialProfile(
  state: AgentState | undefined,
  next: FinancialData,
): AgentState {
  const previous = state?.financial_data ?? DEFAULT_FINANCIAL_DATA;
  return {
    ...state,
    financial_data: next,
    // Nulls survive state synchronization; omitting a key leaves its old report.
    ...(sameProfile(previous, next)
      ? {}
      : {
          budget_analysis: null,
          savings_strategy: null,
          debt_reduction: null,
        }),
  };
}
