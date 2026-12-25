# Copyright 2026 Google LLC
# SPDX-License-Identifier: Apache-2.0

FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7
RUN pip install --no-cache-dir google-antigravity==0.1.24 starlette==1.10.0 uvicorn==0.58.0 && pip check
COPY actor.py signups.py /opt/
ENV HOME=/home/agent ANTIGRAVITY_HOME=/home/agent PYTHONDONTWRITEBYTECODE=1
RUN mkdir -p /home/agent/workspace && chown -R 1000:1000 /home/agent
USER 1000:1000
WORKDIR /home/agent/workspace
ENTRYPOINT ["python", "-m", "uvicorn", "actor:app", "--app-dir", "/opt", "--host", "0.0.0.0", "--port", "80", "--no-proxy-headers", "--no-access-log"]
