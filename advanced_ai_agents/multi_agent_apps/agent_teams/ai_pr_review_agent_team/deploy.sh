#!/usr/bin/env bash
# Deploy the ADK PR review team to Cloud Run. Reads OPENBOT_AGENT_KEY from .env (never printed).
# The model is Gemini (ADK_MODEL, default gemini-4-neon) on Agent Platform, called with the service
# account, so there is no model key. With ADK_MODEL=openai/<model> it reads OPENAI_API_KEY from .env.
# A GITHUB_TOKEN in .env is stored as a secret too; without one, GitHub allows 60 requests an hour.
set -euo pipefail
P=${PROJECT:?Set PROJECT to your Google Cloud project id}; R=${REGION:-us-central1}; S=${SERVICE:-pr-review-adk}
M=${ADK_MODEL:-gemini-4-neon}
cd "$(dirname "$0")"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com aiplatform.googleapis.com --project $P --quiet
SA=$S@$P.iam.gserviceaccount.com
gcloud iam service-accounts describe $SA --project $P >/dev/null 2>&1 || gcloud iam service-accounts create $S --display-name="PR review team (ADK)" --project $P --quiet
# Lets the service call Gemini on Agent Platform without a key.
gcloud projects add-iam-policy-binding $P --member=serviceAccount:$SA --role=roles/aiplatform.user --condition=None --quiet >/dev/null
# A variable's value from .env, read the way a local run reads it (`set -a; . ./.env`), so inline
# comments, quotes and `export` come out right. Only .env counts, not the variable in your shell.
envval() { ( set +eu; unset "$1"; . ./.env >/dev/null 2>&1; printf '%s' "${!1:-}" ); }
secret() {  # name, .env variable
  local value; value=$(envval "$2")
  [[ -n $value ]] || { echo "Set $2 in .env first." >&2; exit 1; }
  gcloud secrets describe $1 --project $P >/dev/null 2>&1 || gcloud secrets create $1 --project $P --replication-policy=automatic --quiet
  printf '%s' "$value" | gcloud secrets versions add $1 --data-file=- --project $P --quiet >/dev/null
  gcloud secrets add-iam-policy-binding $1 --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor --project $P --quiet >/dev/null
}
secret $S-agent-key OPENBOT_AGENT_KEY
SECRETS=OPENBOT_AGENT_KEY=$S-agent-key:latest
if [[ $M == openai/* ]]; then
  secret $S-openai-key OPENAI_API_KEY
  SECRETS=$SECRETS,OPENAI_API_KEY=$S-openai-key:latest
fi
if [[ -n $(envval GITHUB_TOKEN) ]]; then
  secret $S-github-token GITHUB_TOKEN
  SECRETS=$SECRETS,GITHUB_TOKEN=$S-github-token:latest
else
  echo "No GITHUB_TOKEN in .env: the service will call GitHub unauthenticated (60 requests an hour)." >&2
fi
# One instance: in-memory ADK sessions and the shared verdicts must see every run of every Bot.
gcloud run deploy $S --source . --region $R --project $P --service-account $SA --no-invoker-iam-check \
  --set-secrets $SECRETS \
  --set-env-vars ADK_MODEL=$M,GOOGLE_GENAI_USE_ENTERPRISE=true,GOOGLE_CLOUD_PROJECT=$P,GOOGLE_CLOUD_LOCATION=${LOCATION:-global},DEBUG_RUNS=${DEBUG_RUNS:-false},PR_LIMIT=${PR_LIMIT:-10},PR_DAYS=${PR_DAYS:-7},PR_REPO=${PR_REPO:-Shubhamsaboo/awesome-llm-apps} \
  --min-instances 1 --max-instances 1 --no-cpu-throttling --timeout 3600 --memory 1Gi --quiet
U=$(gcloud run services describe $S --region $R --project $P --format='value(status.url)')
echo "URL=$U"; curl -s "$U/health"; echo
