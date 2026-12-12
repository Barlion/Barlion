#!/usr/bin/env python3
"""Chess-in-README bot. Visitors play White via GitHub issues, the bot plays Black."""
import json
import os
import random
import re
import urllib.parse

import chess
import chess.svg

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(ROOT, "state.json")
SVG_PATH = os.path.join(ROOT, "board.svg")
README_PATH = os.path.join(ROOT, "..", "README.md")
RESULT_PATH = "/tmp/chess_result.txt"

REPO = os.environ.get("REPO", "Barlion/Barlion")
BRANCH = os.environ.get("BRANCH", "main")
TITLE = os.environ.get("ISSUE_TITLE", "").strip()
USER = os.environ.get("ISSUE_USER", "someone")
OWNER = REPO.split("/")[0]
DEPTH = 3  # bot strength: 3 plies = beatable on purpose 😈

START = "<!-- CHESS:START -->"
END = "<!-- CHESS:END -->"

VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}


# ---------- state ----------

def new_state(old=None):
    return {
        "fen": chess.STARTING_FEN,
        "moves": [],
        "last": None,
        "over_recorded": False,
        "record": old["record"] if old else {"visitors": 0, "bot": 0, "draws": 0},
        "players": old["players"] if old else {},
    }


def load():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return new_state()


def save(s):
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)


# ---------- engine ----------

def evaluate(board):
    score = 0
    for _, p in board.piece_map().items():
        v = VALUES[p.piece_type]
        score += v if p.color == board.turn else -v
    return score


def negamax(board, depth, alpha, beta):
    if board.is_checkmate():
        return -100000 - depth
    if board.is_game_over():
        return 0
    if depth == 0:
        return evaluate(board)
    best = -10**9
    for m in sorted(board.legal_moves, key=board.is_capture, reverse=True):
        board.push(m)
        score = -negamax(board, depth - 1, -beta, -alpha)
        board.pop()
        best = max(best, score)
        alpha = max(alpha, score)
        if alpha >= beta:
            break
    return best


def pick_bot_move(board):
    scored = []
    for m in board.legal_moves:
        board.push(m)
        scored.append((-negamax(board, DEPTH - 1, -10**9, 10**9), m))
        board.pop()
    top = max(sc for sc, _ in scored)
    return random.choice([m for sc, m in scored if sc >= top - 10])


# ---------- game flow ----------

def issue_link(title, body):
    q = urllib.parse.urlencode({"title": title, "body": body}, quote_via=urllib.parse.quote)
    return "https://github.com/%s/issues/new?%s" % (REPO, q)


NOTE = "Just hit Submit new issue. Don't edit the title!"


def settle(s, board):
    if board.is_game_over() and not s["over_recorded"]:
        key = {"1-0": "visitors", "0-1": "bot"}.get(board.result(), "draws")
        s["record"][key] += 1
        s["over_recorded"] = True


def handle(s, board):
    parts = TITLE.split("|")
    action = parts[1] if len(parts) > 1 else ""

    if action == "new":
        if board.is_game_over() or USER.lower() == OWNER.lower():
            fresh = new_state(s)
            s.clear()
            s.update(fresh)
            board.set_fen(s["fen"])
            return "New game started. You're White, go cook 🔥"
        return "A game is still in progress. Finish it first 😤"

    if action != "move" or len(parts) != 3:
        return "I didn't understand that title. Use the links in the README."

    if board.is_game_over():
        return "That game is over. Start a new one from the README."

    uci = parts[2].strip().lower()
    if not re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?", uci):
        return "`%s` isn't a valid move format." % uci[:12]

    move = chess.Move.from_uci(uci)
    piece = board.piece_at(move.from_square)
    if (
        piece
        and piece.piece_type == chess.PAWN
        and chess.square_rank(move.to_square) == 7
        and not move.promotion
    ):
        move.promotion = chess.QUEEN
    if move not in board.legal_moves:
        return "`%s` isn't a legal move right now 🤨" % uci

    san = board.san(move)
    board.push(move)
    s["moves"].append({"by": USER, "san": san})
    s["players"][USER] = s["players"].get(USER, 0) + 1
    s["last"] = move.uci()

    if board.is_game_over():
        settle(s, board)
        s["fen"] = board.fen()
        return "You played **%s** and the game just ended: %s" % (san, outcome_text(board))

    bot_move = pick_bot_move(board)
    bot_san = board.san(bot_move)
    board.push(bot_move)
    s["moves"].append({"by": "bot", "san": bot_san})
    s["last"] = bot_move.uci()
    settle(s, board)

    out = "You played **%s**, bot replied **%s**." % (san, bot_san)
    if board.is_game_over():
        out += " Game over: " + outcome_text(board)
    return out


def outcome_text(board):
    o = board.outcome()
    if not o:
        return ""
    how = o.termination.name.lower().replace("_", " ")
    if o.winner is True:
        return "visitors win by %s 🎉" % how
    if o.winner is False:
        return "bot wins by %s 💀" % how
    return "draw (%s) 🤝" % how


# ---------- rendering ----------

def render(s, board):
    last = chess.Move.from_uci(s["last"]) if s["last"] else None
    check = board.king(board.turn) if board.is_check() else None
    svg = chess.svg.board(board, lastmove=last, check=check, size=480)
    with open(SVG_PATH, "w", encoding="utf-8") as f:
        f.write(svg)

    n = len(s["moves"])
    img = "https://raw.githubusercontent.com/%s/%s/chess/board.svg?v=%d" % (REPO, BRANCH, n)
    r = s["record"]
    lines = [
        "### ♟️ Beat my README at chess",
        "",
        "You're **White**, the bot is **Black**. Tap a move below, hit **Submit new issue**, "
        "and the board updates in about 30 seconds.",
        "",
        '<p align="center"><img src="%s" width="420" alt="chess board"></p>' % img,
        "",
    ]

    if board.is_game_over():
        new_url = issue_link("chess|new", NOTE)
        lines.append("**Game over: %s** · [▶️ Start a new game](%s)" % (outcome_text(board), new_url))
    else:
        links = sorted((board.san(m), m.uci()) for m in board.legal_moves)
        lines.append("**Your move.** Pick one:")
        lines.append("")
        lines.append(
            " · ".join("[%s](%s)" % (san, issue_link("chess|move|" + uci, NOTE)) for san, uci in links)
        )

    if s["moves"]:
        recent = s["moves"][-6:]
        lines += [
            "",
            "**Recent:** "
            + " → ".join(("@%s %s" % (m["by"], m["san"])) if m["by"] != "bot" else "bot %s" % m["san"] for m in recent),
        ]

    top = sorted(s["players"].items(), key=lambda kv: -kv[1])[:3]
    if top:
        lines += ["", "**Top players:** " + ", ".join("@%s (%d)" % (u, c) for u, c in top)]

    lines += [
        "",
        "**Record:** visitors %d · bot %d · draws %d" % (r["visitors"], r["bot"], r["draws"]),
    ]
    return "\n".join(lines)


def write_readme(section):
    block = "%s\n%s\n%s" % (START, section, END)
    try:
        with open(README_PATH, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    if START in text and END in text:
        text = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda m: block, text, flags=re.S)
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    s = load()
    board = chess.Board(s["fen"])
    msg = "Board refreshed."
    if TITLE:
        msg = handle(s, board)
    s["fen"] = board.fen()
    save(s)
    write_readme(render(s, board))
    with open(RESULT_PATH, "w", encoding="utf-8") as f:
        f.write(msg + "\n\nCheck the board: https://github.com/%s" % OWNER)


if __name__ == "__main__":
    main()
