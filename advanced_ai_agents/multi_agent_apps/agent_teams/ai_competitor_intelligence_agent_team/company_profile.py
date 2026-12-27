"""Create a reviewable starting point for the competitor comparison."""

from urllib.parse import urlsplit

from pydantic import BaseModel, Field


class CompanyProfile(BaseModel):
    company_name: str = Field(min_length=1)
    company_description: str = Field(min_length=1)
    company_mission: str | None = None
    product_features: list[str] = Field(default_factory=list)


def import_profile(client, url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
        raise ValueError("Enter a company website beginning with https:// or http://.")
    result = client.extract(
        [url],
        prompt="Extract the company name, description, mission and product features stated on this page.",
        schema=CompanyProfile.model_json_schema(),
    )
    if not result.success or not result.data:
        raise ValueError("No company profile found. Enter a description manually.")
    profile = CompanyProfile.model_validate(result.data)
    lines = [profile.company_name, profile.company_description]
    if profile.company_mission:
        lines.append(profile.company_mission)
    if profile.product_features:
        lines.append("Features: " + ", ".join(profile.product_features))
    return "\n".join([*lines, f"Source: {url}"])
