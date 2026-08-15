"""
TCP Chat Client — pairs with server.py.

Usage:
    python client.py [--host 127.0.0.1] [--port 5050]
"""

import argparse
import socket
import sys
import threading

ENCODING = "utf-8"


def listen_for_messages(sock: socket.socket) -> None:
    buffer = b""
    while True:
        try:
            chunk = sock.recv(1024)
        except OSError:
            break
        if not chunk:
            print("\n[disconnected from server]")
            break
        buffer += chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            text = line.decode(ENCODING, errors="replace")
            if text == "NICK":
                continue  # handled during handshake, ignore if seen again
            print(text)


def main() -> None:
    parser = argparse.ArgumentParser(description="TCP chat client")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5050)
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((args.host, args.port))

    # Handshake: server asks for a nickname first.
    first = sock.recv(1024).decode(ENCODING).strip()
    if first == "NICK":
        nickname = input("Choose a nickname: ").strip() or "guest"
        sock.sendall((nickname + "\n").encode(ENCODING))

    receiver = threading.Thread(target=listen_for_messages, args=(sock,), daemon=True)
    receiver.start()

    try:
        while True:
            message = input()
            if not message:
                continue
            sock.sendall((message + "\n").encode(ENCODING))
            if message == "/quit":
                break
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        sock.close()
        sys.exit(0)


if __name__ == "__main__":
    main()
