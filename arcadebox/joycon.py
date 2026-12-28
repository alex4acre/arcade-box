"""A picture of a sideways Joy-Con that says what every button does."""
import pygame

from .look import K, Painter
from .sdk.arcade_input import JOYCON_LEFT, JOYCON_RIGHT, built_in, input_active

W, H = 600, 190
BODY = pygame.Rect(80, 32, 440, 132)
TOP, BOTTOM, LEFT, RIGHT = 9, 181, 68, 532      # where the names go, around the Joy-Con
FACE = {"left": ((352, 104), (308, BOTTOM)), "right": ((436, 104), (482, BOTTOM)),
        "down": ((394, 140), (394, BOTTOM)), "up": ((394, 68), (290, 16))}
SL, SR = ((210, 28), (210, TOP)), ((390, 28), (390, TOP))
SHAPES = {      # number: (where it is, where its name goes, size, what's printed on it). Numbered like Linux does
    "left": {2: (*SL, 0, ""), 4: (*SR, 0, ""), 5: ((142, 58), (LEFT, 58), 11, "-"),
             3: ((94, 94), (LEFT, 94), 11, ""), 1: ((94, 128), (LEFT, 128), 11, ""),
             0: ((488, 62), (RIGHT, 62), 9, ""),
             7: (*FACE["left"], 17, ""), 8: (*FACE["right"], 17, ""),
             9: (*FACE["down"], 17, ""), 10: (*FACE["up"], 17, "")},
    "right": {4: (*SL, 0, ""), 6: (*SR, 0, ""), 8: ((478, 58), (RIGHT, 58), 11, "+"),
              7: ((506, 94), (RIGHT, 94), 11, ""), 5: ((506, 128), (RIGHT, 128), 11, ""),
              9: ((112, 62), (LEFT, 62), 9, ""),
              0: (*FACE["left"], 17, ""), 2: (*FACE["right"], 17, ""),
              1: (*FACE["down"], 17, ""), 3: (*FACE["up"], 17, "")},
}
STICK_AT, STICK_SIZE = pygame.Vector2(208, 104), 30
STICK = {"left": 6, "right": 10}        # its number, for pushing it in
AROUND = {"up": (0, -50), "down": (0, 48), "left": (-68, 0), "right": (68, 0)}
SHELL, EDGE, DARK, LIGHT, LINE = (48, 54, 78), (112, 120, 156), (20, 23, 36), (244, 245, 250), (128, 136, 166)
USED, DOWN = (255, 200, 72), (92, 216, 146)


def side(stick):
    return {id(JOYCON_LEFT): "left", id(JOYCON_RIGHT): "right"}.get(id(built_in(stick)))


def picture(stick, mapping, fonts):
    """mapping: {action: source}. Only the buttons that do something, with their names around it.
    What's pressed right now lights up."""
    which, standard = side(stick), built_in(stick)
    does = {source[1]: action for action, source in mapping.items() if source[0] == "button"}
    found = pygame.Surface((W * K, H * K), pygame.SRCALPHA)
    paint = Painter(found)
    names = []

    def name(text, at, button, size):
        """Written at the end of a line that starts at the edge of the button."""
        at, button = pygame.Vector2(at), pygame.Vector2(button)
        word = text.upper()
        box = pygame.Rect(0, 0, fonts[22].size(word)[0], 14)
        box.center = at
        if at.x == LEFT:
            box.right = LEFT
        elif at.x == RIGHT:
            box.left = RIGHT
        away = (at - button).normalize()
        inside = box.inflate(8, 4).clipline(button, box.center)
        paint.line(LINE, button + away * size, inside[0] if inside else at, 1.5)
        names.append((word, box))

    # Small corners at the rail, and big ones at the other side
    paint.rect(SHELL, BODY, 56)
    paint.rect(SHELL, (BODY.x, BODY.y, BODY.w, 74), 14)
    for number, (at, label, size, printed) in SHAPES[which].items():
        if number not in does:
            continue
        color = DOWN if input_active(stick, ["button", number]) else USED
        name(does[number], label, at, size or 6)
        if size:
            paint.circle(color, at, size)
        else:                                           # SL and SR, on the edge
            paint.rect(color, (at[0] - 34, at[1] - 5, 68, 14), 6)
        if printed:
            paint.text(fonts[22], printed, *at, DARK, "center")

    # The stick. A custom one may have been set up while holding it another way.
    pushes = {way: next((a for a, source in mapping.items() if source == standard[way]), None) for way in AROUND}
    pressed = does.get(STICK[which])
    if pressed or any(pushes.values()):
        if all(action == way for way, action in pushes.items()):
            name("move", (STICK_AT.x, BOTTOM), STICK_AT, STICK_SIZE)
        else:
            for way, action in pushes.items():
                if action:
                    name(action, STICK_AT + AROUND[way], STICK_AT, STICK_SIZE)
        if pressed:
            name(f"{pressed} (push in)", (120, BOTTOM), STICK_AT, STICK_SIZE)
        push = pygame.Vector2(input_active(stick, standard["right"]) - input_active(stick, standard["left"]),
                              input_active(stick, standard["down"]) - input_active(stick, standard["up"]))
        paint.circle(DARK, STICK_AT, STICK_SIZE)
        paint.circle(EDGE, STICK_AT, STICK_SIZE, 1.5)
        lit = push or input_active(stick, ["button", STICK[which]])
        paint.circle(DOWN if lit else USED, STICK_AT + push * 9, 20)
    for word, box in names:
        paint.text(fonts[22], word, box.x, box.centery, LIGHT)
    return found


def describe(source):
    """For controllers there is no picture of."""
    kind = source[0]
    if kind == "button":
        return f"button {source[1] + 1}"
    upright = source[2] == 1 if kind == "hat" else source[1] % 2
    way = ("up" if (source[3] > 0 if kind == "hat" else source[2] < 0) else "down") if upright else \
        "right" if source[-1] > 0 else "left"
    return f"d-pad {way}" if kind == "hat" else f"stick {source[1] // 2 + 1} {way}" if source[1] < 4 \
        else f"axis {source[1] + 1}"
