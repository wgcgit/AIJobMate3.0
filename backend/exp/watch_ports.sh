#!/usr/bin/env bash
# 端口看门狗 —— 3000（前端 vite）/ 8010（后端 uvicorn）缺谁拉谁 ✓✓
#
# ⚠️ **为什么要有它** ✓✓：这台机的 vite 曾**静默退出**一次 ⇒ 业主来验收时页面打不开 ✓✗
# ⇒ 每 15 秒查一次端口，缺就拉起来 ⇒ 睡眠期间也不会掉线 ✓✓
#
# 用法：bash exp/watch_ports.sh
set -u
LOG="C:/Users/86134/AppData/Local/Temp/aijm_vite_watch.log"
ROOT="d:/Software/ClaudeCodeProject/AIJobMate3.0"

for i in $(seq 1 300); do
  if ! netstat -ano 2>/dev/null | grep -q "127.0.0.1:3000 .*LISTENING"; then
    echo "$(date +%H:%M:%S) 3000 端口不在 ⇒ 拉起 vite" >> "$LOG"
    (cd "$ROOT/frontend" && VITE_API_TARGET=http://127.0.0.1:8010 nohup npx vite --port 3000 --host 127.0.0.1 >> "$LOG" 2>&1 &)
    sleep 15
  fi
  if ! netstat -ano 2>/dev/null | grep -q "127.0.0.1:8010 .*LISTENING"; then
    echo "$(date +%H:%M:%S) 8010 端口不在 ⇒ 拉起 uvicorn" >> "$LOG"
    (cd "$ROOT/backend" && nohup .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --log-level info >> "$LOG" 2>&1 &)
    sleep 15
  fi
  sleep 15
done
echo "WATCH_END"
