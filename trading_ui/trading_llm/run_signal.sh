#!/bin/bash
# Auto-run trading signal at market open
# Logs output to ~/.trading_signals.log

LOG="$HOME/.trading_signals.log"
DIR="/Users/macbook/Documents/Git_Repos/SwiftUI.worktrees/copilot-worktree-2026-03-12T16-21-10.worktrees/copilot-worktree-2026-03-12T16-42-26/trading_llm"

echo "======================================" >> "$LOG"
echo "$(date '+%Y-%m-%d %H:%M:% Running NIFTY signal" >> "$LOG"S') 
cd "$DIR"
/usr/local/bin/python3 main.py NIFTY --exchange NFO >> "$LOG" 2>&1
echo "" >> "$LOG"
