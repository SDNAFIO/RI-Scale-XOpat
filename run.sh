#!/bin/bash
# ri-scale-xopat — local launch script (no container)
#
# Usage:
#   ./run.sh [DATA_DIR]
#   DATA_DIR=/path/to/slides ./run.sh
#
# Ports used:
#   9000  – xOpat viewer (Node.js)
#   60005 – tile server  (Flask / Python)
#   7000  – xOpat Node API

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# ── Resolve DATA_DIR ─────────────────────────────────────────────────────────
if [ $# -ge 1 ]; then
    export DATA_DIR="$1"
fi
if [ -z "$DATA_DIR" ] && [ -n "$DATA" ]; then
    export DATA_DIR="$DATA"
fi
if [ -z "$DATA_DIR" ]; then
    echo "Usage: $0 <data-dir>  OR  set DATA_DIR / DATA env var"
    exit 1
fi
echo "DATA_DIR: $DATA_DIR"

# ── xOpat setup ──────────────────────────────────────────────────────────────
XOPAT_DIR="$SCRIPT_DIR/xopat"

if [ ! -d "$XOPAT_DIR" ] || [ -z "$(ls -A "$XOPAT_DIR" 2>/dev/null)" ]; then
    echo "xOpat submodule not found. Initialising..."
    (cd "$SCRIPT_DIR" && git submodule update --init --recursive)
fi

# OpenSeadragon (RationAI fork, required by xOpat)
OSD_DIR="$XOPAT_DIR/openseadragon"
if [ ! -d "$OSD_DIR" ]; then
    echo "Cloning RationAI/openseadragon..."
    git clone https://github.com/RationAI/openseadragon.git "$OSD_DIR"
fi
if [ ! -d "$OSD_DIR/node_modules" ]; then
    echo "Installing OpenSeadragon dependencies..."
    (cd "$OSD_DIR" && npm install)
fi

# xOpat npm dependencies
if [ ! -d "$XOPAT_DIR/node_modules" ]; then
    echo "Installing xOpat dependencies..."
    (cd "$XOPAT_DIR" && npm install)
fi

# Copy environment config
mkdir -p "$XOPAT_DIR/env"
cp "$SCRIPT_DIR/xopat_env.json" "$XOPAT_DIR/env/env.json"

# Copy custom patches
if [ -d "$SCRIPT_DIR/custom_patches" ]; then
    mkdir -p "$XOPAT_DIR/src/external"
    for patch in "$SCRIPT_DIR/custom_patches"/*; do
        [ -f "$patch" ] || continue
        cp "$patch" "$XOPAT_DIR/src/external/"
    done
fi

# ── Free ports ───────────────────────────────────────────────────────────────
free_port() {
    local port="$1"
    local pids
    pids=$(ss -tlnp "sport = :$port" 2>/dev/null | grep -oP 'pid=\K[0-9]+' | sort -u)
    if [ -n "$pids" ]; then
        echo "Freeing port $port (PID(s): $pids)..."
        echo "$pids" | xargs kill -9 2>/dev/null || true
        local w=0
        while ss -tlnp "sport = :$port" 2>/dev/null | grep -q LISTEN; do
            sleep 1; w=$((w+1))
            [ "$w" -ge 10 ] && { echo "Warning: port $port still occupied"; break; }
        done
    fi
}
free_port 9000
free_port 60005

# ── Start services ────────────────────────────────────────────────────────────
echo "Starting xOpat (port 9000)..."
(cd "$XOPAT_DIR" && npm run s-node) &

echo "Starting tile server (port 60005)..."
cd "$SCRIPT_DIR"
python3 server.py
