FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7
# Optional CA bundle, for networks whose proxy re-signs HTTPS.
RUN --mount=type=secret,id=ca,target=/run/ca.crt \
    if [ -s /run/ca.crt ]; then export PIP_CERT=/run/ca.crt; fi; \
    pip install --no-cache-dir google-antigravity==0.1.24 starlette==1.10.0 uvicorn==0.58.0
COPY actor.py client.py /opt/
COPY project /home/agent/workspace
RUN chown -R 1000:1000 /home/agent
