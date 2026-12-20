"""An original two-dimensional chess board with a Stockfish UCI backend."""
import subprocess
import re
from gi.repository import Gtk
from client import AppWindow, append, scroll

FILES = "abcdefgh"
PIECES = dict(zip("KQRBNPkqrbnp", "♔♕♖♗♘♙♚♛♜♝♞♟"))


def position(moves):
    commands = "position startpos moves " + " ".join(moves) + "\nd\ngo perft 1\nquit\n"
    result = subprocess.run(["stockfish"], input=commands, capture_output=True, text=True,
                            timeout=10, check=True)
    fen = re.search(r"^Fen: (.+)$", result.stdout, re.M)
    if not fen:
        raise ValueError("This version of Stockfish did not return a position.")
    pieces = {}
    for rank, row in enumerate(fen[1].split()[0].split("/")):
        x = 0
        for item in row:
            if item.isdigit():
                x += int(item)
            else:
                pieces[FILES[x] + str(8-rank)] = item
                x += 1
    legal = re.findall(r"^([a-h][1-8][a-h][1-8][qrbn]?): 1$", result.stdout, re.M)
    check = bool(re.search(r"^Checkers: +\S", result.stdout, re.M))
    return pieces, legal, check


def reply(moves, level):
    commands = "position startpos moves " + " ".join(moves)
    with subprocess.Popen(["stockfish"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as process:
        process.stdin.write(f"setoption name Skill Level value {level}\n{commands}\ngo movetime 500\n")
        process.stdin.flush()
        for line in process.stdout:
            if line.startswith("bestmove "):
                process.stdin.write("quit\n")
                return line.split()[1]
    raise ValueError("Stockfish could not find a move.")


class Board(AppWindow):
    def __init__(self):
        super().__init__("Chess")
        self.set_default_size(645, 540)
        self.tool("New Game", self.new)
        self.tool("Undo", self.undo)
        self.tool("Flip Board", self.flip)
        self.level = Gtk.ComboBoxText()
        for label in ("Two Players", "Easy", "Medium", "Hard"):
            self.level.append_text(label)
        self.level.set_active(1)
        self.tools.add(self.level)
        self.squares = {}
        self.flipped = False
        self.busy = False
        row = Gtk.Box(spacing=12, border_width=12)
        append(self.body, row)
        self.grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True)
        append(row, self.grid)
        self.log = Gtk.Label(yalign=0, xalign=0, selectable=True)
        history = scroll(self.log)
        history.set_size_request(135, -1)
        row.add(history)
        self.file_menu(("New Game", "<Control>n", self.new), ("Undo", "<Control>z", self.undo))
        self.new()

    def new(self):
        if not self.busy:
            self.moves = []
            self.update()

    def undo(self):
        if self.busy or not self.moves:
            return
        self.moves.pop()
        if self.level.get_active() and len(self.moves) % 2:
            self.moves.pop()
        self.update()

    def flip(self):
        if not self.busy:
            self.flipped = not self.flipped
            self.draw()

    def draw(self):
        for child in self.grid.get_children():
            child.destroy()
        self.squares.clear()
        for i in range(64):
            row, col = divmod(63-i if self.flipped else i, 8)
            name = FILES[col] + str(8-row)
            square = Gtk.Button(label=PIECES.get(self.pieces.get(name), " "))
            square.get_style_context().add_class("light-square" if (row+col)%2 == 0 else "dark-square")
            square.set_tooltip_text(name)
            square.connect("clicked", lambda _, cell=name: self.click(cell))
            self.squares[name] = square
            self.grid.attach(square, i%8, i//8, 1, 1)
        self.grid.show_all()
        self.log.set_text("\n".join(f"{i//2+1}. " + "  ".join(self.moves[i:i+2])
                                    for i in range(0, len(self.moves), 2)))

    def update(self):
        self.origin = None
        self.pieces, self.legal, check = position(self.moves)
        self.draw()
        turn = "Black" if len(self.moves)%2 else "White"
        if not self.legal:
            self.status.set_text("Checkmate" if check else "Stalemate")
        else:
            self.status.set_text(turn + " to move" + (" — Check" if check else ""))

    def click(self, name):
        if self.busy:
            return
        moves = [move for move in self.legal if self.origin and move.startswith(self.origin + name)]
        if moves:
            move = moves[0]
            if len(moves) > 1:
                dialog = Gtk.Dialog(title="Promote Pawn", transient_for=self)
                for i, candidate in enumerate(moves):
                    dialog.add_button(PIECES[candidate[-1]], i)
                choice = dialog.run()
                dialog.destroy()
                if choice < 0:
                    return
                move = moves[choice]
            self.moves.append(move)
            self.update()
            level = self.level.get_active()
            if self.legal and level and len(self.moves)%2:
                self.busy = True
                self.work(lambda: self.computer(level), self.done, "Black is thinking…")
            return
        self.origin = name
        for square in self.squares.values():
            square.get_style_context().remove_class("legal")
        for candidate in self.legal:
            if candidate.startswith(name):
                self.squares[candidate[2:4]].get_style_context().add_class("legal")

    def computer(self, level):
        try:
            return reply(self.moves, (0, 1, 8, 18)[level])
        finally:
            self.busy = False

    def done(self, move):
        if move in self.legal:
            self.moves.append(move)
            self.update()


def create(key, args):
    return Board()
