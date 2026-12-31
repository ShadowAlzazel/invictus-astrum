// The lobby socket (/ws/lobby, astrum/lobby.py).
export class LobbySocket {
  constructor(onstate, onerror) {
    this.onstate = onstate;
    this.onerror = onerror;
    this.closed = false;
    this._backoff = 500;
    this._open();
  }
  _open() {
    if (this.closed) return;
    clearTimeout(this._retry);
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = (this.ws = new WebSocket(`${proto}://${location.host}/ws/lobby`));
    ws.onopen = () => { if (this.ws === ws) this._backoff = 500; };
    ws.onmessage = (e) => {
      if (this.ws !== ws) return;
      const m = JSON.parse(e.data);
      if (m.kind === 'error') this.onerror(m.detail); else this.onstate(m);
    };
    ws.onclose = (e) => {
      if (this.ws !== ws || this.closed || e.code === 4401 || e.code === 4403) return;
      const wait = this._backoff;
      this._backoff = Math.min(this._backoff * 2, 8000);
      this._retry = setTimeout(() => this._open(), wait);
    };
  }
  // { do: 'make' | 'join' | 'leave' | 'side' | 'level' | 'start' | 'run' | 'pause' | 'warp' |
  // 'tick' | 'restart' | 'stop', ... }.
  send(msg) {
    if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(msg));
    else this.onerror('Not connected to the lobby: trying again');
  }
  close() {
    this.closed = true;
    clearTimeout(this._retry);
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.close();
      this.ws = null;
    }
  }
}
