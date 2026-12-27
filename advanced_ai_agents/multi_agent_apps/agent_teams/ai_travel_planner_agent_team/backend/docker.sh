#!/bin/sh
set -eu
cd "$(dirname "$0")"
docker build -t "${IMAGE_NAME:-trip-planner:local}" .
