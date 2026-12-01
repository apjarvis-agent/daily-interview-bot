#!/usr/bin/env bash
# Build the image on the k3s node and import it into k3s's containerd. No registry needed.
# Run from the repo root:  deploy/k3s/build-and-import.sh
set -euo pipefail
IMAGE=daily-interview-bot:latest
if command -v docker >/dev/null; then
  docker build -t "$IMAGE" .
  docker save "$IMAGE" | sudo k3s ctr images import -
elif command -v podman >/dev/null; then
  podman build -t "$IMAGE" .
  podman save "$IMAGE" | sudo k3s ctr images import -
else
  echo "Install docker first: sudo apt install -y docker.io && sudo usermod -aG docker \$USER (then re-login)" >&2
  exit 1
fi
echo "Imported $IMAGE into k3s."
