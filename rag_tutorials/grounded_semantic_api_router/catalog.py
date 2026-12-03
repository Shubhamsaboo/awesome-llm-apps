"""Pydantic schemas and a default REST API template catalogue."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ParamKind = Literal["string", "integer", "number", "email", "date", "enum"]


class ParameterSpec(BaseModel):
    """Schema specification for a single API endpoint parameter."""

    name: str
    kind: ParamKind
    description: str
    required: bool = True
    enum_values: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()


class ApiTemplate(BaseModel):
    """An API endpoint template with example natural-language utterances."""

    name: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str
    description: str
    examples: tuple[str, ...]
    parameters: tuple[ParameterSpec, ...] = ()


class RouteCandidate(BaseModel):
    """A candidate API endpoint scored by max-pool similarity."""

    template_name: str
    method: str
    path: str
    score: float
    matched_example: str


class ExtractedValue(BaseModel):
    """A single extracted parameter value with provenance."""

    value: Any
    source: Literal["rule", "llm-grounded"]


class ExtractionResult(BaseModel):
    """Structured parameter extraction output with grounding diagnostics."""

    parameters: dict[str, ExtractedValue] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    rejected_ungrounded: dict[str, Any] = Field(default_factory=dict)
    llm_used: bool = False

    @property
    def ready_to_execute(self) -> bool:
        """Return True when all required parameters were safely populated."""
        return len(self.missing_fields) == 0


class RouteDecision(BaseModel):
    """Combined Stage 1 routing and Stage 2 grounded extraction outcome."""

    query: str
    selected_template: ApiTemplate | None = None
    candidates: list[RouteCandidate] = Field(default_factory=list)
    abstained: bool = False
    extraction: ExtractionResult | None = None


DEFAULT_API_CATALOG: tuple[ApiTemplate, ...] = (
    ApiTemplate(
        name="refund_order",
        method="POST",
        path="/api/v1/orders/{order_id}/refund",
        description="Issue a full or partial refund for a customer order.",
        examples=(
            "Refund 25 dollars on order 8820 because it arrived broken",
            "Issue a refund for order 4120",
            "Give the customer their money back for order #991",
            "Process a partial refund of $15.50 on order 304",
        ),
        parameters=(
            ParameterSpec(
                name="order_id",
                kind="integer",
                description="Numeric identifier of the order to refund.",
                required=True,
                aliases=("order", "order id", "order #"),
            ),
            ParameterSpec(
                name="amount",
                kind="number",
                description="Refund amount in USD.",
                required=False,
                aliases=("amount", "usd", "dollars", "$"),
            ),
            ParameterSpec(
                name="reason",
                kind="string",
                description="Customer-stated reason for the refund.",
                required=False,
                aliases=("reason", "because"),
            ),
        ),
    ),
    ApiTemplate(
        name="reset_password",
        method="POST",
        path="/api/v1/auth/password-reset",
        description="Send a password reset email to a registered user account.",
        examples=(
            "Send a password reset link to alice@example.com",
            "Reset the password for user bob@company.io",
            "User forgot their password, trigger recovery email",
            "Unlock account login and email reset instructions",
        ),
        parameters=(
            ParameterSpec(
                name="email",
                kind="email",
                description="Verified email address of the account.",
                required=True,
                aliases=("email", "account", "user"),
            ),
        ),
    ),
    ApiTemplate(
        name="get_invoice",
        method="GET",
        path="/api/v1/billing/invoices",
        description="Fetch billing invoices filtered by date range or status.",
        examples=(
            "Fetch paid invoices from 2026-10-01 to 2026-10-31",
            "Show overdue billing statements for last month",
            "List open invoices starting 2026-09-01",
            "Download my invoice history",
        ),
        parameters=(
            ParameterSpec(
                name="start_date",
                kind="date",
                description="Inclusive start date (YYYY-MM-DD).",
                required=False,
                aliases=("from", "start", "since"),
            ),
            ParameterSpec(
                name="end_date",
                kind="date",
                description="Inclusive end date (YYYY-MM-DD).",
                required=False,
                aliases=("to", "end", "until"),
            ),
            ParameterSpec(
                name="status",
                kind="enum",
                description="Invoice payment state.",
                required=False,
                enum_values=("paid", "open", "overdue", "void"),
            ),
        ),
    ),
    ApiTemplate(
        name="create_support_ticket",
        method="POST",
        path="/api/v1/support/tickets",
        description="Open a new customer support ticket with priority level.",
        examples=(
            "Open a high priority support ticket for checkout timeout",
            "Create a support issue about webhook failures",
            "Escalate urgent bug report from user@domain.com",
            "File a low priority help request",
        ),
        parameters=(
            ParameterSpec(
                name="priority",
                kind="enum",
                description="Ticket urgency level.",
                required=True,
                enum_values=("low", "medium", "high", "urgent"),
            ),
            ParameterSpec(
                name="reporter_email",
                kind="email",
                description="Optional contact email for the ticket reporter.",
                required=False,
                aliases=("from", "email", "reporter"),
            ),
            ParameterSpec(
                name="summary",
                kind="string",
                description="Short issue description taken from the request.",
                required=False,
                aliases=("for", "about", "summary", "subject"),
            ),
        ),
    ),
    ApiTemplate(
        name="cancel_subscription",
        method="POST",
        path="/api/v1/subscriptions/{subscription_id}/cancel",
        description="Cancel an active recurring billing subscription.",
        examples=(
            "Cancel subscription 7741 immediately",
            "Stop auto-renewal for subscription #512",
            "End recurring plan for subscription 908",
            "Terminate billing subscription",
        ),
        parameters=(
            ParameterSpec(
                name="subscription_id",
                kind="integer",
                description="Numeric subscription ID to cancel.",
                required=True,
                aliases=("subscription", "sub", "plan id"),
            ),
            ParameterSpec(
                name="timing",
                kind="enum",
                description="When cancellation takes effect.",
                required=False,
                enum_values=("immediately", "period_end"),
            ),
        ),
    ),
    ApiTemplate(
        name="invite_team_member",
        method="POST",
        path="/api/v1/workspace/invites",
        description="Invite a teammate to the workspace with a specific role.",
        examples=(
            "Invite sara@acme.dev to the workspace as an editor",
            "Add member dev@startup.io with viewer role",
            "Send workspace invite to alex@team.org as admin",
            "Grant team access to a colleague",
        ),
        parameters=(
            ParameterSpec(
                name="email",
                kind="email",
                description="Email address of the person being invited.",
                required=True,
                aliases=("invite", "email", "member"),
            ),
            ParameterSpec(
                name="role",
                kind="enum",
                description="Workspace permission role.",
                required=True,
                enum_values=("viewer", "editor", "admin"),
            ),
        ),
    ),
)
