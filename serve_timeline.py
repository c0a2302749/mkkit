"""
mkkit Timeline Web Viewer

シミュレーションを実行しながら、ブラウザ上でリアルタイムに
プロポーザルとディスカッションの流れを表示します。

使い方:
    uv run serve_timeline.py --turns 50 --agents 10 --llm mock
    uv run serve_timeline.py --seed 42 --turns 20 --agents 5 --port 8080
"""

import argparse
import asyncio
import json
import os
import queue
import sys
import threading
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Dict, List

project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.runner import SimulationRunner
from src.streams import set_event_producer, WebStreamingProducer
from src.io_manager import IOManager

# ---------------------------------------------------------------------------
# 埋め込み HTML (シングルページアプリ)
# ---------------------------------------------------------------------------
INDEX_HTML = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>mkkit Timeline</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  background:#f5f5f5;color:#1a1a1a;padding:0}
#app{max-width:680px;margin:0 auto;padding:0}
header{position:sticky;top:0;z-index:10;
  background:#fff;border-bottom:1px solid #e0e0e0;
  padding:14px 20px;display:flex;align-items:center;gap:12px;
  backdrop-filter:blur(8px)}
header h1{font-size:18px;font-weight:700;flex:1}
.status-dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.status-connected{background:#22c55e;box-shadow:0 0 6px rgba(34,197,94,.5)}
.status-disconnected{background:#ef4444;box-shadow:0 0 6px rgba(239,68,68,.5)}
#turn-info{font-size:13px;color:#666;background:#f0f0f0;
  padding:3px 10px;border-radius:12px}
#item-count{font-size:12px;color:#999}
#timeline{padding:8px 12px 80px}
.turn-sep{text-align:center;color:#aaa;font-size:12px;margin:16px 0 8px;
  display:flex;align-items:center;gap:12px}
.turn-sep::before,.turn-sep::after{content:"";flex:1;height:1px;background:#e0e0e0}
.card{background:#fff;border-radius:12px;padding:14px 16px;margin-bottom:8px;
  box-shadow:0 1px 3px rgba(0,0,0,.06);
  border-left:4px solid #e0e0e0;
  animation:slideIn .3s ease-out}
@keyframes slideIn{from{opacity:0;transform:translateY(-16px)}to{opacity:1;transform:translateY(0)}}
.card-proposal{border-left-color:#3b82f6}
.card-support{border-left-color:#22c55e}
.card-oppose{border-left-color:#ef4444}
.card-comment{border-left-color:#9ca3af}
.card-header{display:flex;align-items:center;gap:8px;margin-bottom:6px;font-size:13px}
.agent-id{font-weight:600;color:#1a1a1a}
.persona-badge{font-size:10px;padding:1px 6px;border-radius:8px;
  background:#e8e8e8;color:#555;font-weight:600}
.persona-X{background:#fecaca;color:#b91c1c}
.persona-W{background:#fef08a;color:#854d0e}
.persona-S{background:#dbeafe;color:#1e40af}
.type-badge{font-size:10px;padding:1px 6px;border-radius:8px;
  background:#e0e7ff;color:#4338ca;font-weight:600}
.stance-badge{font-size:10px;padding:1px 6px;border-radius:8px;font-weight:600}
.stance-support{background:#dcfce7;color:#166534}
.stance-oppose{background:#fce4ec;color:#c62828}
.stance-comment{background:#f3f4f6;color:#6b7280}
.card-title{font-size:15px;font-weight:600;margin-bottom:4px;color:#111}
.card-body{font-size:14px;color:#333;line-height:1.5;word-break:break-word}
.card-footer{display:flex;align-items:center;gap:12px;margin-top:8px;
  font-size:12px;color:#999}
.card-footer .votes{color:#666;font-weight:500}
.timestamp{color:#aaa}
.empty-state{text-align:center;color:#999;padding:60px 20px;font-size:14px}
#end-banner{text-align:center;padding:20px;color:#666;font-size:14px;font-weight:600;
  background:#f0fdf4;border:1px solid #bbf7d0;border-radius:12px;margin:12px 0}
</style>
</head>
<body>
<div id="app">
  <header>
    <h1>mkkit Timeline</h1>
    <span id="status-dot" class="status-dot status-disconnected"></span>
    <span id="turn-info">Turn 0</span>
    <span id="item-count">0 items</span>
  </header>
  <div id="timeline">
    <div class="empty-state" id="empty-msg">Waiting for simulation events…</div>
  </div>
</div>
<script>
(function(){
  const PAGE_SIZE = 200;
  let itemCount = 0;
  let turn = 0;
  const el = document.getElementById('timeline');
  const emptyMsg = document.getElementById('empty-msg');
  const statusDot = document.getElementById('status-dot');
  const turnInfo = document.getElementById('turn-info');
  const countEl = document.getElementById('item-count');

  function updateMeta() {
    turnInfo.textContent = 'Turn ' + turn;
    countEl.textContent = itemCount + ' items';
  }

  function addCard(html) {
    emptyMsg.style.display = 'none';
    const div = document.createElement('div');
    div.innerHTML = html;
    el.insertBefore(div.firstElementChild, el.firstChild);
    itemCount++;
    // 上限を超えたら古い要素を削除
    while (el.children.length > PAGE_SIZE + 1) { // +1 for emptyMsg
      if (el.lastChild === emptyMsg) break;
      el.removeChild(el.lastChild);
    }
    updateMeta();
  }

  function addTurnSep(turnNum) {
    const html = '<div class="turn-sep">Turn ' + turnNum + '</div>';
    addCard(html);
  }

  function turnOf(ev) {
    return ev.turn || ev.created_turn || 0;
  }

  function handleEvent(data) {
    const topic = data.topic;
    const ev = data.event;
    if (!ev) return;
    if (topic === 'system') {
      if (ev.type === 'simulation_end') {
        document.getElementById('end-banner') ||
          el.insertAdjacentHTML('afterbegin', '<div id="end-banner">Simulation complete</div>');
        statusDot.className = 'status-dot status-disconnected';
      }
      return;
    }
    const t = turnOf(ev);
    if (t > turn) { turn = t; addTurnSep(turn); }

    if (topic === 'proposals') {
      const card = buildProposalCard(ev);
      addCard(card);
    } else if (topic === 'discussion_messages') {
      const card = buildDiscussionCard(ev);
      addCard(card);
    }
  }

  function buildProposalCard(ev) {
    const aid = esc(ev.author_id || '?');
    const persona = esc(ev.metadata?.persona || '');
    const personaClass = persona ? 'persona-' + persona : '';
    const title = esc(ev.title || '');
    const content = esc(trunc(ev.content || '', 280));
    const pid = ev.proposal_id || '?';
    const votes = ev.vote_count != null ? ev.vote_count : 0;
    const ts = esc(ev.timestamp ? ev.timestamp : (ev.created_turn ? 'Turn ' + ev.created_turn : ''));
    const badge = persona ? '<span class="persona-badge ' + personaClass + '">' + persona + '</span>' : '';
    return '<div class="card card-proposal">'
      + '<div class="card-header">'
      + '<span class="type-badge">PROPOSAL</span>'
      + '<span class="agent-id">' + aid + '</span>'
      + badge
      + '<span class="timestamp">' + ts + '</span>'
      + '</div>'
      + '<div class="card-title">#' + pid + ' ' + title + '</div>'
      + '<div class="card-body">' + content + '</div>'
      + '<div class="card-footer"><span class="votes">Votes: ' + votes + '</span></div>'
      + '</div>';
  }

  function buildDiscussionCard(ev) {
    const aid = esc(ev.speaker_id || '?');
    const persona = esc(ev.metadata?.persona || '');
    const personaClass = persona ? 'persona-' + persona : '';
    const stance = (ev.stance || 'comment').toLowerCase();
    const content = esc(trunc(ev.content || '', 280));
    const pid = ev.proposal_id || '?';
    const ts = esc(ev.timestamp || '');
    const badge = persona ? '<span class="persona-badge ' + personaClass + '">' + persona + '</span>' : '';
    return '<div class="card card-' + stance + '">'
      + '<div class="card-header">'
      + '<span class="stance-badge stance-' + stance + '">' + stance.toUpperCase() + '</span>'
      + '<span class="agent-id">' + aid + '</span>'
      + badge
      + '<span style="color:#999;font-size:12px">on #' + pid + '</span>'
      + '<span class="timestamp">' + ts + '</span>'
      + '</div>'
      + '<div class="card-body">' + content + '</div>'
      + '</div>';
  }

  function esc(s) {
    if (typeof s !== 'string') return '';
    return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
      .replace(/"/g,'&quot;').replace(/'/g,'&#039;');
  }

  function trunc(s, n) {
    if (s.length <= n) return s;
    return s.slice(0, n) + '…';
  }

  // Initial data fetch
  fetch('/api/initial?limit=30')
    .then(r => r.json())
    .then(data => {
      const items = [];
      if (data.proposals) items.push(...data.proposals.map(e => ({topic:'proposals',event:e})));
      if (data.discussions) items.push(...data.discussions.map(e => ({topic:'discussion_messages',event:e})));
      items.sort((a,b) => ((a.event.turn||0) - (b.event.turn||0)) || ((a.event.message_id||0) - (b.event.message_id||0)));
      // Render in chronological order (oldest first → bottom of list)
      const frag = document.createDocumentFragment();
      let lastTurn = 0;
      for (const item of items) {
        const t = item.event.turn || 0;
        if (t > lastTurn) {
          const sep = document.createElement('div');
          sep.className = 'turn-sep';
          sep.textContent = 'Turn ' + t;
          frag.appendChild(sep);
          lastTurn = t;
        }
        const cardDiv = document.createElement('div');
        if (item.topic === 'proposals') cardDiv.innerHTML = buildProposalCard(item.event);
        else cardDiv.innerHTML = buildDiscussionCard(item.event);
        frag.appendChild(cardDiv.firstElementChild);
      }
      el.innerHTML = '';
      el.appendChild(frag);
      emptyMsg.style.display = items.length ? 'none' : '';
      itemCount = items.length;
      turn = lastTurn;
      updateMeta();
    })
    .catch(() => {});

  // SSE
  const es = new EventSource('/events');
  es.onmessage = function(e) {
    try {
      const data = JSON.parse(e.data);
      if (data.topic === 'system' && data.event && data.event.type === 'heartbeat') return;
      handleEvent(data);
      statusDot.className = 'status-dot status-connected';
    } catch(_) {}
  };
  es.onerror = function() {
    statusDot.className = 'status-dot status-disconnected';
  };
  es.onopen = function() {
    statusDot.className = 'status-dot status-connected';
  };
})();
</script>
</body>
</html>"""

# ---------------------------------------------------------------------------
# HTTP ハンドラ
# ---------------------------------------------------------------------------

class TimelineHandler(BaseHTTPRequestHandler):
    """プロデューサとキューをクラス変数として受け取る"""
    producer: WebStreamingProducer = None  # type: ignore
    event_queue: queue.Queue = None  # type: ignore

    def do_GET(self):
        if self.path == "/events":
            self._handle_sse()
        elif self.path.startswith("/api/initial"):
            self._handle_initial()
        elif self.path == "/health":
            self._json_response({"status": "ok"})
        else:
            self._handle_index()

    def _handle_index(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(INDEX_HTML.encode("utf-8"))

    def _handle_initial(self):
        data = self.producer.get_initial_data(limit=50)
        self._json_response(data)

    def _handle_sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        q: queue.Queue = self.event_queue
        try:
            while True:
                try:
                    record = q.get(timeout=20)
                    line = f"data: {json.dumps(record, ensure_ascii=False)}\n\n"
                    self.wfile.write(line.encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _json_response(self, obj: Any, status: int = 200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass  # suppress default request logging


# ---------------------------------------------------------------------------
# サーバ起動
# ---------------------------------------------------------------------------

def start_server(host: str, port: int, producer: WebStreamingProducer,
                 event_queue: queue.Queue) -> HTTPServer:
    TimelineHandler.producer = producer
    TimelineHandler.event_queue = event_queue
    server = HTTPServer((host, port), TimelineHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True,
                              name="http-server")
    thread.start()
    return server


# ---------------------------------------------------------------------------
# シミュレーション実行
# ---------------------------------------------------------------------------

async def run_simulation(args: argparse.Namespace,
                         producer: WebStreamingProducer) -> None:
    set_event_producer(producer)
    project_root = Path(__file__).parent
    logs_root = project_root / "logs"
    runner = SimulationRunner(project_root, args)
    await runner.run_scenarios(logs_root)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="mkkit Timeline Web Viewer — シミュレーションを実行しながらTLをリアルタイム表示",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
例:
  uv run serve_timeline.py --turns 50 --agents 10 --llm mock
  uv run serve_timeline.py --seed 42 --turns 20 --agents 5 --port 8080
""")
    p.add_argument("--turns", type=int, default=50, help="ターン数")
    p.add_argument("--agents", type=int, default=5, help="エージェント数")
    p.add_argument("--balance", type=int, default=100, help="初期残高")
    p.add_argument("--llm", default="mock", choices=["mock", "local", "azure"],
                   help="LLM プロバイダ (default: mock)")
    p.add_argument("--verbose", action="store_true", help="詳細ログ")
    p.add_argument("--stream", action="store_true",
                   help="CLI にもライブ表示 (--llm mock では無視)")
    p.add_argument("--seed", type=int, default=None, help="乱数シード")
    p.add_argument("--port", type=int, default=8765,
                   help="Web サーバのポート番号 (default: 8765)")
    p.add_argument("--host", default="127.0.0.1",
                   help="バインドアドレス (default: 127.0.0.1)")
    p.add_argument("--no-browser", action="store_true",
                   help="ブラウザを自動で開かない")
    return p.parse_args(argv)


def main():
    args = parse_args()
    event_queue: queue.Queue = queue.Queue(maxsize=2000)
    producer = WebStreamingProducer(event_queue)

    server = start_server(args.host, args.port, producer, event_queue)
    url = f"http://{args.host}:{args.port}"
    print(f"\n  [WEB] Timeline: {url}")
    print(f"  [SSE] Endpoint: {url}/events\n")

    if not args.no_browser:
        webbrowser.open(url)

    try:
        asyncio.run(run_simulation(args, producer))
    except KeyboardInterrupt:
        print("\nInterrupted")
    finally:
        producer.mark_ended()
        server.shutdown()
        print("Server stopped.")


if __name__ == "__main__":
    main()
