"""A picture of a sideways Joy-Con that says what every button does."""
import pygame

from .sdk.arcade_input import JOYCON_LEFT, JOYCON_RIGHT, built_in, input_active

W, H = 440, 150
SHAPES = {      # number: (what's on it, x, y, size). The buttons are numbered like Linux does
    "left": {2: ("SL", 130, 8, 0), 4: ("SR", 310, 8, 0), 5: ("-", 62, 42, 11), 6: ("", 128, 92, 30),
             1: ("L", 14, 112, 11), 3: ("ZL", 14, 78, 11), 0: ("", 408, 46, 9),
             7: ("", 272, 88, 17), 8: ("", 356, 88, 17), 9: ("", 314, 124, 17), 10: ("", 314, 52, 17)},
    "right": {4: ("SL", 130, 8, 0), 6: ("SR", 310, 8, 0), 8: ("+", 398, 42, 11), 10: ("", 128, 92, 30),
              5: ("R", 426, 112, 11), 7: ("ZR", 426, 78, 11), 9: ("", 32, 46, 9),
              0: ("", 272, 88, 17), 2: ("", 356, 88, 17), 1: ("", 314, 124, 17), 3: ("", 314, 52, 17)},
}
STICK = {"left": 6, "right": 10}        # pushed in
AROUND = {"up": (0, -44), "down": (0, 44), "left": (-50, 0), "right": (50, 0)}
BODY, EDGE, DARK, LIGHT, GRAY = (58, 68, 104), (112, 124, 168), (24, 27, 44), (240, 242, 250), (112, 118, 146)
USED, DOWN = (255, 200, 60), (120, 220, 130)


def side(stick):
    return {id(JOYCON_LEFT): "left", id(JOYCON_RIGHT): "right"}.get(id(built_in(stick)))


def picture(stick, mapping, fonts):
    """mapping: {action: source}. What's pressed right now lights up."""
    which = side(stick)
    standard, shape = built_in(stick), SHAPES[which]
    does = {source[1]: action for action, source in mapping.items() if source[0] == "button"}
    found = pygame.Surface((W, H), pygame.SRCALPHA)

    def write(text, x, y, size, color):
        image = fonts[size].render(text, True, color)
        found.blit(image, image.get_rect(center=(x, y)))

    def button(number, name, x, y, size):
        action, pressed = does.get(number), input_active(stick, ["button", number])
        color = DOWN if pressed else USED if action else DARK
        label = (action or name).upper()
        if not size:                                    # SL and SR, on the edge
            pygame.draw.rect(found, color, (x - 34, y - 8, 68, 20), border_radius=6)
            return write(label, x, y + 2, 18, DARK if action else GRAY)
        pygame.draw.circle(found, color, (x, y), size)
        pygame.draw.circle(found, EDGE, (x, y), size, 1)
        if action and len(label) > 1 or action and size < 17:
            # Too long for the button, so next to it, where there's room.
            width = fonts[18].size(label)[0] // 2
            if size < 17:
                write(name, x, y, 18, DARK)
                x += (size + 6 + width) * (1 if x < W // 2 else -1)
                return write(label, x, y, 18, LIGHT)
            pygame.draw.rect(found, color, (x - width - 6, y - 12, width * 2 + 12, 24), border_radius=12)
            return write(label, x, y, 18, DARK)
        write(label, x, y, 26 if action else 18, DARK if action else GRAY)

    pygame.draw.rect(found, BODY, (0, 16, W, H - 16), border_top_left_radius=14, border_top_right_radius=14,
                     border_bottom_left_radius=60, border_bottom_right_radius=60)
    pygame.draw.rect(found, EDGE, (0, 16, W, H - 16), 2, border_top_left_radius=14, border_top_right_radius=14,
                     border_bottom_left_radius=60, border_bottom_right_radius=60)
    for number, (name, x, y, size) in shape.items():
        if number != STICK[which]:
            button(number, name, x, y, size)

    # The stick. A custom one may have been set up while holding it another way.
    name, x, y, size = shape[STICK[which]]
    pushes = {way: next((a for a, source in mapping.items() if source == standard[way]), None) for way in AROUND}
    pygame.draw.circle(found, DARK, (x, y), size)
    pygame.draw.circle(found, EDGE, (x, y), size, 2)
    dx = input_active(stick, standard["right"]) - input_active(stick, standard["left"])
    dy = input_active(stick, standard["down"]) - input_active(stick, standard["up"])
    top = (x + dx * 9, y + dy * 9)
    pressed = STICK[which] in does
    pygame.draw.circle(found, DOWN if dx or dy else USED if pressed or any(pushes.values()) else GRAY, top, 21)
    if all(action == way for way, action in pushes.items()):
        write("MOVE", *top, 18, DARK)
    else:
        for way, action in pushes.items():
            if action:
                write(action.upper(), x + AROUND[way][0], y + AROUND[way][1], 18, LIGHT)
    if pressed:
        write(does[STICK[which]].upper(), x, y + size + 10, 18, LIGHT)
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
