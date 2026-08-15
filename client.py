"""
TCP Chat Client — v2, rich terminal UI.

Pairs with server.py's JSON-line protocol. Renders join/leave events,
chat, private messages, and errors with color, and gives each user a
consistent color based on their nickname.

Usage:
    python client.py [--host 127.0.0.1] [--port 5050]

In-chat commands:
    /who              list who's online
    /nick <name>      change your nickname
    /msg <user> text  send a private message
    /clear            clear the screen
    /help             show this list
    /quit             disconnect
"""

import argparse
import json
import socket
import sys
import threading

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

ENCODING = "utf-8"

PALETTE = [
    "cyan", "magenta", "green", "yellow", "blue",
    "bright_red", "bright_green", "bright_yellow",
    "bright_blue", "bright_magenta", "bright_cyan",
]

console = Console()
my_nick = ""


def color_for(nick: str) -> str:
    return PALETTE[hash(nick) % len(PALETTE)]


def recv_line(sock: socket.socket) -> str | None:
    buffer = b""
    while True:
        try:
            chunk = sock.recv(1)
        except OSError:
            return None
        if not chunk:
            return None
        if chunk == b"\n":
            break
        buffer += chunk
    return buffer.decode(ENCODING, errors="replace")


def send_json(sock: socket.socket, payload: dict) -> None:
    try:
        sock.sendall((json.dumps(payload) + "\n").encode(ENCODING))
    except OSError:
        console.print("[bold red]Lost connection to server.[/bold red]")


def render_chat(msg: dict) -> None:
    name = msg["from"]
    color = color_for(name)
    line = Text()
    line.append(f"[{msg['ts']}] ", style="dim")
    line.append(f"{name}", style=f"bold {color}")
    line.append(": ")
    line.append(msg["text"])
    console.print(line)


def render_private(msg: dict) -> None:
    from_name = msg["from"]
    to_name = msg["to"]
    direction = "to you" if to_name == my_nick else f"to {to_name}"
    color = color_for(from_name if to_name == my_nick else to_name)
    line = Text()
    line.append(f"[{msg['ts']}] ", style="dim")
    line.append("(private) ", style="bold magenta")
    line.append(f"{from_name} {direction}", style=f"bold {color}")
    line.append(": ")
    line.append(msg["text"])
    console.print(line)


def render_system(text: str) -> None:
    console.print(Text(f"* {text}", style="italic yellow"))


def render_error(text: str) -> None:
    console.print(Text(f"! {text}", style="bold red"))


def render_who(users: list[str]) -> None:
    parts = Text("Online: ")
    for i, u in enumerate(users):
        parts.append(u, style=f"bold {color_for(u)}")
        if i < len(users) - 1:
            parts.append(", ")
    console.print(parts)


def listen_for_messages(sock: socket.socket) -> None:
    while True:
        raw = recv_line(sock)
        if raw is None:
            console.print("\n[bold red][disconnected from server][/bold red]")
            break
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            continue

        mtype = msg.get("type")
        if mtype == "chat":
            render_chat(msg)
        elif mtype == "private":
            render_private(msg)
        elif mtype == "system":
            render_system(msg["text"])
        elif mtype == "error":
            render_error(msg["text"])
        elif mtype == "who":
            render_who(msg["users"])
        elif mtype == "history":
            if msg["messages"]:
                console.print(Text("--- recent history ---", style="dim"))
                for m in msg["messages"]:
                    render_chat(m)
                console.print(Text("--- end history ---\n", style="dim"))


def print_help() -> None:
    console.print(Panel.fit(
        "[bold]/who[/bold]              list who's online\n"
        "[bold]/nick[/bold] <name>      change your nickname\n"
        "[bold]/msg[/bold] <user> text  send a private message\n"
        "[bold]/clear[/bold]            clear the screen\n"
        "[bold]/help[/bold]             show this list\n"
        "[bold]/quit[/bold]             disconnect",
        title="Commands",
        border_style="cyan",
    ))


def main() -> None:
    global my_nick

    parser = argparse.ArgumentParser(description="TCP chat client v2")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5050)
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((args.host, args.port))
    except OSError as e:
        console.print(f"[bold red]Couldn't connect to {args.host}:{args.port} — {e}[/bold red]")
        sys.exit(1)

    # --- handshake (before the receiver thread starts) ---
    raw = recv_line(sock)
    prompt_msg = json.loads(raw) if raw else {}
    if prompt_msg.get("type") == "nick_prompt":
        nickname = console.input("[bold cyan]Choose a nickname:[/bold cyan] ").strip() or "guest"
        send_json(sock, {"type": "nick", "nick": nickname})

    raw = recv_line(sock)
    welcome = json.loads(raw) if raw else {}
    my_nick = welcome.get("nick", nickname)
    if my_nick != nickname:
        console.print(f"[yellow]'{nickname}' was taken — you're '{my_nick}' instead.[/yellow]")

    console.print(Panel.fit(
        f"Connected as [bold {color_for(my_nick)}]{my_nick}[/bold {color_for(my_nick)}]\n"
        f"Online now: {', '.join(welcome.get('online', []))}\n"
        f"Type [bold]/help[/bold] for commands.",
        title="TCP Chat",
        border_style="green",
    ))

    receiver = threading.Thread(target=listen_for_messages, args=(sock,), daemon=True)
    receiver.start()

    try:
        while True:
            try:
                raw_input_line = console.input()
            except (KeyboardInterrupt, EOFError):
                break

            line = raw_input_line.strip()
            if not line:
                continue

            if line == "/quit":
                send_json(sock, {"type": "quit"})
                break
            elif line == "/help":
                print_help()
            elif line == "/clear":
                console.clear()
            elif line == "/who":
                send_json(sock, {"type": "cmd", "cmd": "who"})
            elif line.startswith("/nick "):
                new_nick = line[len("/nick "):].strip()
                send_json(sock, {"type": "nick_change", "nick": new_nick})
                my_nick = new_nick
            elif line.startswith("/msg "):
                rest = line[len("/msg "):]
                if " " not in rest:
                    render_error("usage: /msg <user> <message>")
                    continue
                to, text = rest.split(" ", 1)
                send_json(sock, {"type": "msg", "to": to, "text": text})
            elif line.startswith("/"):
                render_error(f"unknown command: {line.split()[0]} (try /help)")
            else:
                send_json(sock, {"type": "chat", "text": line})
    finally:
        sock.close()


if __name__ == "__main__":
    main()