#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# Institutional Exam Portal — Execution Sandbox Docker Image Builder
#
# Builds all custom language runtimes and preview container images required by
# the execution sandbox and SQL judge.
#
# Usage:
#   ./build-images.sh [--pull-standard]
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================================"
echo " Building Institutional Exam Portal Sandbox Images"
echo " Working directory: ${SCRIPT_DIR}"
echo "============================================================"

# 1. Django Live Preview & Question Runtime
echo "--> [1/5] Building examportal-django:5.0..."
docker build -t examportal-django:5.0 -f Dockerfile.django .

# 2. TypeScript Judge Runtime
echo "--> [2/5] Building examportal-typescript:5.4..."
docker build -t examportal-typescript:5.4 -f Dockerfile.typescript .

# 3. C# / .NET 8.0 Judge Runtime
echo "--> [3/5] Building examportal-csharp:8.0..."
docker build -t examportal-csharp:8.0 -f Dockerfile.csharp .

# 4. Kotlin 1.9 Judge Runtime
echo "--> [4/5] Building examportal-kotlin:1.9..."
docker build -t examportal-kotlin:1.9 -f Dockerfile.kotlin .

# 5. MySQL / MariaDB SQL Sandbox Runtime
echo "--> [5/5] Building examportal-mysql:11.8..."
docker build -t examportal-mysql:11.8 -t examportal-mysql:latest -f Dockerfile.mysql .

# Optional: Pre-pull standard base runtimes
if [[ "${1:-}" == "--pull-standard" ]]; then
    echo "============================================================"
    echo " Pre-pulling standard base execution images..."
    echo "============================================================"
    STANDARD_IMAGES=(
        "python:3.11-alpine"
        "node:20-alpine"
        "gcc:13-bookworm"
        "eclipse-temurin:17-alpine"
        "golang:1.22-alpine"
        "rust:1.78-alpine"
        "php:8.3-cli-alpine"
        "r-base:4.3.3"
    )
    for img in "${STANDARD_IMAGES[@]}"; do
        echo "--> Pulling ${img}..."
        docker pull "${img}"
    done
fi

echo "============================================================"
echo " All execution sandbox images built successfully!"
echo "============================================================"
