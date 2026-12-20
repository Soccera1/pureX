"""Small, bounded interpreter for plain-text scripts. No shell or host-language evaluation."""
import json
import itertools
import operator
import re

from catalog import APPS

NAMES = {app.title.casefold(): key for key, app in APPS.items()}
NAMES["finder"] = "Finder"
TOKEN = re.compile(r'\s*("(?:\\.|[^"\\])*"|[0-9]+(?:\.[0-9]+)?|[a-z_]\w*|<=|>=|!=|[{}()+*/&=<>≤≥≠,-])', re.I)
OPS = {
    "or": (1, lambda x, y: bool(x or y)), "and": (2, lambda x, y: bool(x and y)),
    "=": (3, operator.eq), "is": (3, operator.eq), "!=": (3, operator.ne), "≠": (3, operator.ne),
    ">": (3, operator.gt), "<": (3, operator.lt), "<=": (3, operator.le), ">=": (3, operator.ge),
    "≤": (3, operator.le), "≥": (3, operator.ge), "contains": (3, lambda x, y: y in x),
    "&": (4, lambda x, y: x + y if isinstance(x, list) and isinstance(y, list) else text(x) + text(y)),
    "+": (5, operator.add), "-": (5, operator.sub),
    "*": (6, operator.mul), "/": (6, operator.truediv), "div": (6, operator.floordiv), "mod": (6, operator.mod)
}


def text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return ", ".join(map(text, value))
    return str(value)


HANDLER = re.compile(r"(?:on|to)\s+([a-z_]\w*)\s*\(([^)]*)\)", re.I)


class ExitRepeat(Exception):
    pass


class HandlerReturn(Exception):
    pass


class CancelScript(Exception):
    pass


class Expression:
    def __init__(self, source, variables, call=None):
        self.call = call
        self.variables = variables
        self.tokens = []
        source = source.strip()
        position = 0
        while position < len(source):
            match = TOKEN.match(source, position)
            if not match:
                raise ValueError(f"Invalid expression near {source[position:position+20]}")
            token = match[1]
            self.tokens.append(token if token.startswith('"') else token.casefold())
            position = match.end()
        self.index = 0

    def peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else ""

    def take(self, expected=None):
        token = self.peek()
        if not token or (expected and token != expected):
            raise ValueError("Expected " + (expected or "a value"))
        self.index += 1
        return token

    def atom(self):
        token = self.take()
        if token == "(":
            value = self.parse()
            self.take(")")
            return value
        if token == "{":
            items = []
            if self.peek() != "}":
                items.append(self.parse())
                while self.peek() == ",":
                    self.take()
                    items.append(self.parse())
            self.take("}")
            return items
        if token == "-":
            return -self.atom()
        if token == "not":
            return not self.parse(3)
        if token in ("count", "length"):
            if self.peek() == "of":
                self.take()
            return len(self.atom())
        if token in ("words", "paragraphs", "characters") and self.peek() == "of":
            self.take()
            value = text(self.atom())
            if token == "words":
                return value.split()
            if token == "paragraphs":
                return value.splitlines()
            return list(value)
        if token in ("first", "last"):
            kind = self.take()
            self.take("of")
            values = self.atom()
            if kind == "word":
                values = text(values).split()
            elif kind == "paragraph":
                values = text(values).splitlines()
            elif kind not in ("item", "character"):
                raise ValueError("Unknown collection " + kind)
            return values[0 if token == "first" else -1]
        if token in ("item", "character", "word", "paragraph"):
            index = self.atom()
            self.take("of")
            if not isinstance(index, int) or index == 0:
                raise ValueError("Item indexes start at 1.")
            values = self.atom()
            if token == "word":
                values = text(values).split()
            elif token == "paragraph":
                values = text(values).splitlines()
            return values[index - 1 if index > 0 else index]
        if token in ("text", "button") and self.peek() == "returned":
            self.take()
            self.take("of")
            self.take("result")
            return self.variables.get(token + " returned", "")
        if token[0] == '"' or token[0].isdigit():
            return json.loads(token)
        if self.call and self.peek() == "(":
            self.take()
            args = []
            if self.peek() != ")":
                args.append(self.parse())
                while self.peek() == ",":
                    self.take()
                    args.append(self.parse())
            self.take(")")
            return self.call(token, args)
        if token not in self.variables:
            raise ValueError(f"Unknown variable {token}")
        return self.variables[token]

    def parse(self, minimum=1):
        left = self.atom()
        while self.peek() == "as":
            self.take()
            kind = self.take()
            conversions = {"text": text, "string": text, "integer": int, "real": float,
                           "number": float, "list": lambda v: v if isinstance(v, list) else [v]}
            if kind not in conversions:
                raise ValueError("Unsupported conversion to " + kind)
            left = conversions[kind](left)
        while self.peek() in OPS:
            symbol = self.peek()
            precedence, operation = OPS[symbol]
            if precedence < minimum:
                break
            self.take()
            if symbol == "is" and self.peek() == "not":
                self.take()
                operation = operator.ne
            right = self.parse(precedence + 1)
            if symbol in ("+", "-", "*", "/", "div", "mod"):
                if not all(isinstance(n, (int, float)) for n in (left, right)):
                    raise ValueError("Arithmetic requires numbers.")
            left = operation(left, right)
            if isinstance(left, int) and left.bit_length() > 8192:
                raise ValueError("Number too large.")
            if isinstance(left, (list, str)) and len(left) > 65536:
                raise ValueError("Value too large.")
        return left


def expression(source, variables, call=None):
    parser = Expression(source, variables, call)
    result = parser.parse()
    if parser.peek():
        raise ValueError("Unexpected " + parser.peek())
    return result


def statements(source):
    stack = []
    block = []
    for number, raw in enumerate(source.splitlines(), 1):
        # Only a comment outside a quoted string ends the statement.
        match = re.match(r'(?:"(?:\\.|[^"\\])*"|(?!--)[^"])*', raw)
        line = match[0].strip()
        if raw[match.end():].startswith('"'):
            raise ValueError(f"Line {number} — Unterminated string")
        if not line or line.startswith("--"):
            continue
        lower = line.casefold()
        if lower.startswith("end ") or lower in ("else", "end"):
            if not stack:
                raise ValueError(f"Line {number} — Unexpected {line}")
            kind, parent = stack[-1]
            if lower == "else" and kind == "if":
                block = parent[-1][3]
                stack[-1] = ("else", parent)
            elif kind.startswith("handler:") and lower in ("end", "end " + kind.split(":")[1]):
                stack.pop()
                block = parent
            elif lower == "end " + ("if" if kind == "else" else kind):
                stack.pop()
                block = parent
            else:
                raise ValueError(f"Line {number} — Unexpected {line}")
            continue
        children, alternative = [], []
        block.append((number, line, children, alternative))
        handler = HANDLER.fullmatch(lower)
        if handler and stack:
            raise ValueError(f"Line {number} — Handlers must be declared at top level.")
        if handler or re.fullmatch(r'if .+ then|repeat(?: .+)?|tell application "[^"]+"', lower):
            kind = "handler:" + handler[1] if handler else lower.split()[0]
            stack.append((kind, block))
            block = children
    if stack:
        raise ValueError("Missing end " + stack[-1][0])
    return block


class Interpreter:
    def __init__(self, perform=None):
        self.variables = {"true": True, "false": False, "return": "\n", "space": " ", "tab": "\t"}
        self.actions = []
        self.perform = perform
        self.remaining = 10000
        self.launch_count = 0
        self.line = 0
        self.handlers = {}
        self.depth = 0

    def prepare(self, program):
        main = []
        for statement in program:
            number, line, children, _ = statement
            match = HANDLER.fullmatch(line.casefold())
            if not match:
                main.append(statement)
                continue
            args = [name.strip() for name in match[2].split(",")] if match[2].strip() else []
            if len(set(args)) != len(args) or any(not re.fullmatch(r"[a-z_]\w*", name) for name in args):
                raise ValueError(f"Invalid handler arguments on line {number}.")
            if match[1] in self.handlers:
                raise ValueError("Duplicate handler " + match[1])
            self.handlers[match[1]] = (args, children)
        return main

    def call(self, name, args):
        if name not in self.handlers:
            raise ValueError("Unknown handler " + name)
        parameters, block = self.handlers[name]
        if len(parameters) != len(args):
            raise ValueError(f"{name} expects {len(parameters)} arguments.")
        self.spend()
        if self.depth >= 32:
            raise ValueError("Too many nested handler calls.")
        previous = self.variables
        caller = self.line
        self.depth += 1
        self.variables = previous.copy()
        self.variables.update(zip(parameters, args))
        try:
            self.run(block)
        except HandlerReturn as result:
            return result.args[0]
        except ExitRepeat:
            raise ValueError("Exit repeat outside a loop.")
        finally:
            self.variables = previous
            self.depth -= 1
        self.line = caller
        return ""

    def value(self, source):
        return expression(source, self.variables, self.call)

    def emit(self, name, value):
        if name in ("activate", "document", "location", "folder"):
            self.launch_count += 1
            if self.launch_count > 10:
                raise ValueError("Too many window requests in this script.")
        self.remaining -= len(str(value)) // 256
        self.spend()
        self.actions.append((name, value))
        if self.perform:
            result = self.perform(name, value)
            if result is False:
                raise CancelScript()
            if isinstance(result, dict):
                self.variables.update(result)
        return name == "return"

    def loop(self, spec):
        counter = re.fullmatch(r"with (\w+) from (.+?) to (.+?)(?: by (.+))?", spec, re.I)
        each = re.fullmatch(r"with (\w+) in (.+)", spec, re.I)
        if counter:
            start, finish = self.value(counter[2]), self.value(counter[3])
            step = self.value(counter[4]) if counter[4] else 1
            return counter[1].casefold(), range(start, finish + (1 if step > 0 else -1), step)
        if each:
            return each[1].casefold(), self.value(each[2])
        return None, range(self.value(re.sub(r" times?$", "", spec, flags=re.I)))

    def spend(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise ValueError("Script step limit reached.")

    def run(self, block, target=None):
        for number, line, children, alternative in block:
            self.line = number
            self.spend()
            assignment = re.fullmatch(r"set (\w+) to (.+)", line, re.I)
            condition = re.fullmatch(r"if (.+) then", line, re.I)
            repeat = re.fullmatch(r"repeat(?: (.+))?", line, re.I)
            tell = re.fullmatch(r'tell application "([^"]+)"(?: to (.+))?', line, re.I)
            command = re.fullmatch(r"(display dialog|display alert|return|log) (.+)", line, re.I)
            document = re.fullmatch(r"make new document(?: with properties \{text:\s*(.+)\})?", line, re.I)
            folder = re.fullmatch(r"open (home|desktop|documents folder)", line, re.I)
            location = re.fullmatch(r"open location (.+)", line, re.I)
            if self.depth and (line.casefold() == "return" or (command and command[1].casefold() == "return")):
                raise HandlerReturn(self.value(command[2]) if command else "")
            if line.casefold() == "exit repeat":
                raise ExitRepeat()
            if assignment:
                self.variables[assignment[1].casefold()] = self.value(assignment[2])
            elif condition:
                chosen = children if self.value(condition[1]) else alternative
                if self.run(chosen, target):
                    return True
            elif repeat:
                condition = re.fullmatch(r"(while|until) (.+)", repeat[1] or "", re.I)
                if condition or not repeat[1]:
                    name, values = None, itertools.count()
                else:
                    name, values = self.loop(repeat[1])
                for value in values:
                    self.spend()
                    if condition and bool(self.value(condition[2])) == (condition[1].casefold() == "until"):
                        break
                    if name:
                        self.variables[name] = value
                    try:
                        if self.run(children, target):
                            return True
                    except ExitRepeat:
                        break
            elif tell:
                application = NAMES.get(tell[1].casefold())
                if not application:
                    raise ValueError("Unknown application " + tell[1])
                commands = [(number, tell[2], [], [])] if tell[2] else children
                if self.run(commands, application):
                    return True
            elif target and line.casefold() in ("activate", "launch"):
                self.emit("activate", target)
            elif target == "Finder" and folder:
                self.emit("folder", folder[1].casefold())
            elif target == "TextEdit" and document:
                self.emit("document", text(self.value(document[1])) if document[1] else "")
            elif location:
                uri = text(self.value(location[1]))
                if not uri.startswith(("https://", "http://")):
                    raise ValueError("Choose a web address beginning with https:// or http://.")
                self.emit("location", uri)
            elif command:
                name = command[1].casefold()
                prompt = re.fullmatch(r"(.+) default answer (.+)", command[2], re.I)
                if name == "display dialog" and prompt:
                    value = (text(self.value(prompt[1])), text(self.value(prompt[2])))
                    name = "prompt"
                    self.variables.update({"text returned": value[1], "button returned": "OK"})
                else:
                    value = text(self.value(command[2]))
                if self.emit(name, value):
                    return True
            elif re.match(r"\w+\s*\(", line):
                self.variables["result"] = self.value(line)
            elif line.lower() == "beep":
                self.emit("beep", "")
            else:
                raise ValueError("Unsupported statement or application.")
        return False


def interpret(source, perform=None):
    program = statements(source)
    runtime = Interpreter(perform)
    try:
        runtime.run(runtime.prepare(program))
    except CancelScript:
        pass
    except ExitRepeat:
        raise ValueError(f"Line {runtime.line} — Exit repeat outside a loop.")
    except (ArithmeticError, IndexError, TypeError, ValueError, RecursionError) as exc:
        raise ValueError(f"Line {runtime.line} — {exc}") from exc
    return runtime.actions
