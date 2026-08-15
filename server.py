"""
Custom TCP Chat Server — built on raw sockets (no frameworks).

Reinforces:
- Socket programming (TCP, bind/listen/accept)
- Concurrency (one thread per client)
- Simple application-level protocol design (newline-delimited messages)
- Thread-safe shared state (client list protected by a lock)

Usage:
    python server.py [--host 0.0.0.0] [--port 5050]
"""

import argparse
import socket
import threading
from datetime import datetime

HOST = "0.0.0.0"
PORT = 5050
ENCODING = "utf-8"

# clients: dict mapping socket -> nickname
clients = {}
clients_lock = threading.Lock()


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")


def broadcast(message: str, exclude_socket: socket.socket | None = None) -> None:
    """Send a message to every connected client, optionally skipping one socket."""
    dead = []
    with clients_lock:
        for client_socket in clients:
            if client_socket is exclude_socket:
                continue
            try:
                client_socket.sendall((message + "\n").encode(ENCODING))
            except OSError:
                dead.append(client_socket)
        for client_socket in dead:
            clients.pop(client_socket, None)


def handle_client(client_socket: socket.socket, address) -> None:
    nickname = None
    try:
        # First message from a client is always treated as their nickname.
        client_socket.sendall("NICK\n".encode(ENCODING))
        raw_nick = recv_line(client_socket)
        if raw_nick is None:
            client_socket.close()
            return
        nickname = raw_nick.strip() or f"guest-{address[1]}"

        with clients_lock:
            clients[client_socket] = nickname

        log(f"{nickname} connected from {address[0]}:{address[1]}")
        broadcast(f"* {nickname} joined the chat", exclude_socket=client_socket)
        client_socket.sendall(
            f"Welcome, {nickname}! Type a message and hit enter. Use /quit to leave.\n".encode(ENCODING)
        )

        while True:
            line = recv_line(client_socket)
            if line is None:
                break
            line = line.strip()
            if not line:
                continue
            if line == "/quit":
                break
            if line == "/who":
                with clients_lock:
                    names = ", ".join(sorted(clients.values()))
                client_socket.sendall(f"* Online: {names}\n".encode(ENCODING))
                continue

            log(f"{nickname}: {line}")
            broadcast(f"{nickname}: {line}", exclude_socket=client_socket)

    except (ConnectionResetError, BrokenPipeError):
        pass
    finally:
        with clients_lock:
            clients.pop(client_socket, None)
        client_socket.close()
        if nickname:
            log(f"{nickname} disconnected")
            broadcast(f"* {nickname} left the chat")


def recv_line(client_socket: socket.socket) -> str | None:
    """Read a single newline-terminated message from a socket.

    Raw TCP has no notion of 'messages' — it's just a byte stream — so we
    define our own tiny protocol: every message ends with \\n. This function
    buffers bytes until it sees one.
    """
    buffer = b""
    while True:
        chunk = client_socket.recv(1)
        if not chunk:
            return None  # connection closed
        if chunk == b"\n":
            break
        buffer += chunk
    return buffer.decode(ENCODING, errors="replace")


def main() -> None:
    parser = argparse.ArgumentParser(description="Custom TCP chat server")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind((args.host, args.port))
    server_socket.listen()

    log(f"Chat server listening on {args.host}:{args.port}")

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
