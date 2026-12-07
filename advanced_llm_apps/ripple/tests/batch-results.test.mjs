import test from "node:test";
import assert from "node:assert/strict";
import { evaluate } from "../jev.mjs";

const input = (count) => ({
  source: { before: "Online.", after: "In person." },
  sentences: Array.from({ length: count }, (_, i) => ({
    id: `b0s${i}`,
    text: `Sentence ${i}.`,
    section: "",
  })),
});
const answer = {
  choice: "likely_conflict",
  probabilities: { likely_conflict: 0.95 },
};

async function withResponses(respond, run) {
  const originalFetch = globalThis.fetch;
  const originalKey = process.env.TYPESAFE_API_KEY;
  process.env.TYPESAFE_API_KEY = "synthetic-test-key";
  let calls = 0;
  globalThis.fetch = async (_url, options) => {
    const ids = Object.keys(JSON.parse(options.body).questions);
    return new Response(JSON.stringify(respond(ids, ++calls)), { status: 200 });
  };
  try {
    await run(() => calls);
  } finally {
    globalThis.fetch = originalFetch;
    if (originalKey === undefined) delete process.env.TYPESAFE_API_KEY;
    else process.env.TYPESAFE_API_KEY = originalKey;
  }
}

test("a batch cannot supply or overwrite another batch's classification", async () => {
  await withResponses(
    (ids, call) => ({
      answers: {
        ...Object.fromEntries(ids.map((id) => [id, answer])),
        ...(call === 1
          ? {
              b0s12: {
                choice: "unaffected",
                probabilities: { likely_conflict: 0 },
              },
            }
          : {}),
      },
    }),
    async () => {
      await assert.rejects(evaluate(input(24)), /batch results/);
    },
  );
});

test("an incomplete batch stops further paid classification work", async () => {
  await withResponses(
    (ids, call) => ({
      answers: Object.fromEntries(
        (call === 1 ? ids.slice(1) : ids).map((id) => [id, answer]),
      ),
    }),
    async (calls) => {
      await assert.rejects(evaluate(input(36)), /incomplete/);
      assert.equal(calls(), 2);
    },
  );
});

test("complete batches retain input order and confidence classification", async () => {
  await withResponses(
    (ids) => ({
      answers: Object.fromEntries(
        [...ids].reverse().map((id) => [
          id,
          {
            choice: "likely_conflict",
            probabilities: { likely_conflict: id === "b0s12" ? 0.6 : 0.95 },
          },
        ]),
      ),
    }),
    async (calls) => {
      const result = await evaluate(input(13));
      assert.deepEqual(
        result.results.map((row) => row.id),
        Array.from({ length: 13 }, (_, i) => `b0s${i}`),
      );
      assert.equal(result.results[0].status, "likely_conflict");
      assert.equal(result.results[12].status, "worth_reviewing");
      assert.equal(calls(), 2);
    },
  );
});
