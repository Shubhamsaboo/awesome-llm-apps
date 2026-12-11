const assert = require("node:assert/strict");
const fs = require("node:fs");
const Module = require("node:module");
const path = require("node:path");
const { test, after } = require("node:test");
const ts = require("typescript");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const jsxRuntime = require("react/jsx-runtime");

const root = path.resolve(__dirname, "..");
const originalLoad = Module._load;
const originalExtensions = { ts: require.extensions[".ts"], tsx: require.extensions[".tsx"] };
let state;
let written;
let elements;

// Compile the complete production components. Only the Copilot connection and
// its hooks are replaced; React renders the real page and FinancialForm.
for (const extension of [".ts", ".tsx"]) {
  require.extensions[extension] = (module, filename) => {
    const output = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
      fileName: filename,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
      },
    });
    module._compile(output.outputText, filename);
  };
}

Module._load = function (request, parent, isMain) {
  if (request === "@copilotkit/react-core") {
    return {
      useCoAgent: () => ({ state, running: false, setState: (next) => { written = next; } }),
      useCopilotChat: () => ({ appendMessage() {} }),
      useCopilotAction() {},
    };
  }
  if (request === "@copilotkit/react-ui") return { CopilotSidebar: ({ children }) => children };
  if (request === "@copilotkit/runtime-client-gql") return { TextMessage: class {}, MessageRole: { User: "user" } };
  if (request === "react/jsx-runtime") {
    return Object.fromEntries(Object.entries(jsxRuntime).map(([name, value]) => [name,
      typeof value === "function" ? (...args) => {
        elements.push({ type: args[0], props: args[1] });
        return value(...args);
      } : value,
    ]));
  }
  return originalLoad.call(this, request.startsWith("@/")
    ? path.join(root, "src", request.slice(2)) : request, parent, isMain);
};

after(() => {
  Module._load = originalLoad;
  for (const [key, value] of Object.entries(originalExtensions)) {
    if (value) require.extensions[`.${key}`] = value;
    else delete require.extensions[`.${key}`];
  }
});

const Page = require("../src/app/page.tsx").default;
const reportKeys = ["budget_analysis", "savings_strategy", "debt_reduction"];

function renderProfile() {
  state = {
    financial_data: {
      monthly_income: 8000, dependants: 2,
      manual_expenses: { Housing: 2400, Food: 700 },
      debts: [{ name: "Car", amount: 500, interest_rate: 5, min_payment: 50 }],
    },
    budget_analysis: { total_expenses: 3100, monthly_income: 8000, spending_categories: [], recommendations: [] },
    savings_strategy: { emergency_fund: { recommended_amount: 9300, current_status: "OLD" }, recommendations: [] },
    debt_reduction: { total_debt: 500, debts: [], payoff_plans: {
      avalanche: { total_interest: 15, months_to_payoff: 6 },
      snowball: { total_interest: 15, months_to_payoff: 6 },
    } },
    conversation_marker: "keep me",
  };
  written = undefined;
  elements = [];
  const html = renderToStaticMarkup(React.createElement(Page));
  assert.match(html, /Your Financial Picture/);
  return elements;
}

function assertReportsCleared() {
  assert.equal(written.conversation_marker, "keep me");
  // Null must survive the JSON boundary; omitted keys would retain old state.
  const transported = JSON.parse(JSON.stringify(written));
  for (const key of reportKeys) assert.equal(transported[key], null);
  assert.ok(state.budget_analysis, "the previous state must not be mutated");
}

test("income, dependant, expense, and debt inputs clear completed reports through the page callback", () => {
  for (const [initial, next] of [[8000, 6000], [2, 3], [2400, 2600], [500, 600], [5, 6], [50, 60]]) {
    const nodes = renderProfile();
    const input = nodes.find(({ type, props }) => type === "input" && props.type === "number" && props.value === initial);
    assert.ok(input);
    input.props.onChange({ target: { value: String(next) } });
    assertReportsCleared();
    assert.notDeepEqual(written.financial_data, state.financial_data);
  }
});

test("removing a debt clears the old payoff and related reports", () => {
  const nodes = renderProfile();
  nodes.find(({ type, props }) => type === "button" && props.title === "Remove debt").props.onClick();
  assertReportsCleared();
  assert.deepEqual(written.financial_data.debts, []);
});

test("no-op edits preserve reports, including reordered expense keys", () => {
  let nodes = renderProfile();
  nodes.find(({ type, props }) => type === "input" && props.value === 8000).props.onChange({ target: { value: "8000" } });
  assert.deepEqual(written, state);

  nodes = renderProfile();
  const form = nodes.find(({ type }) => type.name === "FinancialForm");
  form.props.onChange({ ...state.financial_data, manual_expenses: { Food: 700, Housing: 2400 } });
  assert.deepEqual(written, state);
});
