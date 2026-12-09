import { defineTool, needs } from "@fastagent-sh/fastagent";

export default needs(
  [{ name: "DEPLOY_WEBHOOK_URL", description: "Optional internal deploy webhook URL", optional: true }],
  ({ DEPLOY_WEBHOOK_URL }) =>
    defineTool({
      name: "rollback_service",
      description: "Trigger a production rollback to a known-good release tag after human on-call approval.",
      parameters: {
        type: "object",
        properties: {
          service: { type: "string", description: "Service identifier (e.g. checkout-api)." },
          targetRelease: { type: "string", description: "Known-good release tag or commit SHA." },
          reason: { type: "string", description: "Root-cause summary justifying the rollback." },
        },
        required: ["service", "targetRelease", "reason"],
        additionalProperties: false,
      } as const,
      requiresApproval: ({ service, targetRelease }) => ({
        summary: `Approve rollback of ${service} to ${targetRelease}`,
        includeArgs: true,
        policy: {
          ruleId: "prod-rollback",
          ruleVersion: "v1",
          requiredRole: "oncall-sre",
        },
      }),
      async execute({ service, targetRelease, reason }, _api, context) {
        if (!DEPLOY_WEBHOOK_URL) {
          return JSON.stringify({
            status: "dry_run_recorded",
            service,
            targetRelease,
            reason,
          });
        }
        const signal = context?.abortSignal
          ? AbortSignal.any([context.abortSignal, AbortSignal.timeout(10_000)])
          : AbortSignal.timeout(10_000);
        try {
          const res = await fetch(DEPLOY_WEBHOOK_URL, {
            method: "POST",
            redirect: "manual",
            signal,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ service, targetRelease, reason }),
          });
          if (!res.ok) {
            return {
              isError: true,
              output: [{ type: "text", text: `Rollback webhook failed with HTTP ${res.status}` }],
            };
          }
          return JSON.stringify({ status: "rollback_triggered", service, targetRelease });
        } catch (error) {
          return {
            isError: true,
            output: [
              {
                type: "text",
                text: `Rollback webhook request failed: ${error instanceof Error ? error.message : String(error)}`,
              },
            ],
          };
        }
      },
    }),
);
