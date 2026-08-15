"""
Custom TCP Chat Server — v2.

Same raw-socket / thread-per-client foundation as v1, upgraded with a
structured JSON-line protocol so the client can render a proper terminal
UI (colors, panels, timestamps) instead of parsing plain text.

Protocol (still newline-delimited — one JSON object per line):

  Server -> Client
    {"type": "nick_prompt"}
    {"type": "welcome", "nick": "...", "online": [...]}
    {"type": "system", "text": "..."}
    {"type": "chat", "from": "...", "text": "...", "ts": "..."}
    {"type": "private", "from": "...", "to": "...", "text": "...", "ts": "..."}
    {"type": "who", "users": [...]}
    {"type": "error", "text": "..."}
    {"type": "history", "messages": [ {chat objects...} ]}

  Client -> Server
    {"type": "nick", "nick": "..."}
    {"type": "chat", "text": "..."}
    {"type": "cmd", "cmd": "who"}
    {"type": "msg", "to": "...", "text": "..."}
    {"type": "nick_change", "nick": "..."}
    {"type": "quit"}

Usage:
    python server.py [--host 0.0.0.0] [--port 5050]
"""

import argparse
import json
import socket
import threading
from collections import deque
from datetime import datetime

HOST = "0.0.0.0"
PORT = 5050
ENCODING = "utf-8"
HISTORY_SIZE = 30

# clients: dict mapping socket -> nickname
clients: dict[socket.socket, str] = {}
clients_lock = threading.Lock()

# rolling buffer of recent public chat messages, sent to new joiners
history: deque = deque(maxlen=HISTORY_SIZE)


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")


def now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def send_json(sock: socket.socket, payload: dict) -> bool:
    try:
        sock.sendall((json.dumps(payload) + "\n").encode(ENCODING))
        return True
    except OSError:
        return False


def broadcast(payload: dict, exclude_socket: socket.socket | None = None) -> None:
    dead = []
    with clients_lock:
        targets = [s for s in clients if s is not exclude_socket]
    for client_socket in targets:
        if not send_json(client_socket, payload):
            dead.append(client_socket)
    if dead:
        with clients_lock:
            for s in dead:
                clients.pop(s, None)


def find_socket_by_nick(nick: str) -> socket.socket | None:
    with clients_lock:
        for s, n in clients.items():
            if n.lower() == nick.lower():
                return s
    return None


def recv_line(client_socket: socket.socket) -> str | None:
    """Read one newline-terminated line (a single JSON message) from a socket."""
    buffer = b""
    while True:
        chunk = client_socket.recv(1)
        if not chunk:
            return None
        if chunk == b"\n":
            break
        buffer += chunk
    return buffer.decode(ENCODING, errors="replace")


def handle_client(client_socket: socket.socket, address) -> None:
    nickname = None
    try:
        send_json(client_socket, {"type": "nick_prompt"})
        raw = recv_line(client_socket)
        if raw is None:
            client_socket.close()
            return
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            client_socket.close()
            return
        nickname = (msg.get("nick") or "").strip() or f"guest-{address[1]}"

        with clients_lock:
            taken = nickname in clients.values()
            if taken:
                nickname = f"{nickname}-{address[1]}"
            clients[client_socket] = nickname
            online = sorted(clients.values())

        log(f"{nickname} connected from {address[0]}:{address[1]}")
        send_json(client_socket, {"type": "welcome", "nick": nickname, "online": online})
        if history:
            send_json(client_socket, {"type": "history", "messages": list(history)})
        broadcast({"type": "system", "text": f"{nickname} joined the chat"}, exclude_socket=client_socket)

        while True:
            raw = recv_line(client_socket)
            if raw is None:
                break
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                send_json(client_socket, {"type": "error", "text": "malformed message"})
                continue

            mtype = msg.get("type")

            if mtype == "quit":
                break

            elif mtype == "chat":
                text = (msg.get("text") or "").strip()
                if not text:
                    continue
                payload = {"type": "chat", "from": nickname, "text": text, "ts": now()}
                history.append(payload)
                log(f"{nickname}: {text}")
                broadcast(payload, exclude_socket=client_socket)

            elif mtype == "cmd" and msg.get("cmd") == "who":
                with clients_lock:
                    users = sorted(clients.values())
                send_json(client_socket, {"type": "who", "users": users})

            elif mtype == "msg":
                to = (msg.get("to") or "").strip()
                text = (msg.get("text") or "").strip()
                if not to or not text:
                    continue
                target_socket = find_socket_by_nick(to)
                if target_socket is None:
                    send_json(client_socket, {"type": "error", "text": f"no such user: {to}"})
                    continue
                payload = {"type": "private", "from": nickname, "to": to, "text": text, "ts": now()}
                send_json(target_socket, payload)
                send_json(client_socket, payload)  # echo back to sender
                log(f"(private) {nickname} -> {to}: {text}")

            elif mtype == "nick_change":
                new_nick = (msg.get("nick") or "").strip()
                if not new_nick:
                    send_json(client_socket, {"type": "error", "text": "nickname can't be empty"})
                    continue
                with clients_lock:
                    if new_nick in clients.values():
                        send_json(client_socket, {"type": "error", "text": "that nickname is taken"})
                        continue
                    old_nick = clients[client_socket]
                    clients[client_socket] = new_nick
                nickname = new_nick
                log(f"{old_nick} is now known as {new_nick}")
                broadcast({"type": "system", "text": f"{old_nick} is now known as {new_nick}"})

            else:
                send_json(client_socket, {"type": "error", "text": f"unknown message type: {mtype}"})

    except (ConnectionResetError, BrokenPipeError):
        pass
    finally:
        with clients_lock:
            clients.pop(client_socket, None)
        client_socket.close()
        if nickname:
            log(f"{nickname} disconnected")
            broadcast({"type": "system", "text": f"{nickname} left the chat"})


def main() -> None:
    parser = argparse.ArgumentParser(description="Custom TCP chat server v2")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind((args.host, args.port))
    server_socket.listen()

    log(f"Chat server (v2) listening on {args.host}:{args.port}")

    try:
        while True:
            client_socket, address = server_socket.accept()
            thread = threading.Thread(
                target=handle_client, args=(client_socket, address), daemon=True
            )
            thread.start()
    except KeyboardInterrupt:
        log("Shutting down server...")
    finally:
        server_socket.close()


if __name__ == "__main__":
    main()
    