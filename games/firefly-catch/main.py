"""Firefly Catch: move the jar, catch fireflies, dodge wasps."""
import math
import os
import random
from pathlib import Path

import pygame
from arcade_input import Controls

import settings

W, H = 320, 180
NIGHT, HILL, GRASS = (16, 20, 48), (26, 38, 62), (30, 64, 48)
GLOW, WASP, WHITE = (255, 232, 110), (240, 120, 40), (245, 245, 235)
GLASS, PINK = (170, 210, 230), (255, 160, 200)      # the jars of player 1 and player 2

pygame.init()
screen = pygame.display.set_mode((W, H), pygame.SCALED | pygame.FULLSCREEN)
pygame.display.set_caption("Firefly Catch")
pygame.mouse.set_visible(False)
clock = pygame.time.Clock()
small, big = pygame.font.Font(None, 16), pygame.font.Font(None, 36)
controls = Controls()

save_file = Path(os.environ.get("ARCADE_SAVE_DIR", ".")) / "best.txt"
stars = [(random.randrange(W), random.randrange(110)) for _ in range(40)]


def load_best():
    try:
        return int(save_file.read_text())
    except (OSError, ValueError):
        return 0


def write(text, font, x, y, color=WHITE):
    image = font.render(text, True, color)
    screen.blit(image, (x - image.get_width() // 2, y))


def draw_background():
    screen.fill(NIGHT)
    for star in stars:
        screen.set_at(star, WHITE)
    pygame.draw.circle(screen, (225, 225, 205), (270, 32), 13)
    pygame.draw.ellipse(screen, HILL, (-60, 110, 260, 120))
    pygame.draw.ellipse(screen, HILL, (130, 120, 280, 120))
    pygame.draw.rect(screen, GRASS, (0, 164, W, 16))


def draw_jar(x, hurt, color):
    if hurt % 8 < 4:
        pygame.draw.rect(screen, color, (x - 10, 146, 20, 20), 2, border_radius=4)
        pygame.draw.rect(screen, color, (x - 12, 143, 24, 4), border_radius=2)


def draw_bug(bug):
    x, y = int(bug["x"]), int(bug["y"])
    if bug["wasp"]:
        pygame.draw.ellipse(screen, WASP, (x - 6, y - 4, 12, 8))
        pygame.draw.line(screen, (40, 24, 16), (x - 1, y - 4), (x - 1, y + 3), 2)
        pygame.draw.line(screen, (40, 24, 16), (x + 3, y - 3), (x + 3, y + 2), 1)
        pygame.draw.ellipse(screen, WHITE, (x - 4, y - 8, 7, 5), 1)
    else:
        pygame.draw.circle(screen, (92, 88, 62), (x, y), 6)
        pygame.draw.circle(screen, GLOW, (x, y), 3)


def show_message(title, lines):
    """Wait for A. Returns False to leave the game."""
    while not controls.quit:
        controls.update(pygame.event.get())
        if controls.pressed("a"):
            return True
        if controls.pressed("b"):
            return False
        draw_background()
        write(title, big, W // 2, 42, GLOW)
        for i, line in enumerate(lines):
            write(line, small, W // 2, 82 + i * 16)
        pygame.display.flip()
        clock.tick(60)
    return False


def play_round():
    """Returns each player's score. Player 2 joins by moving."""
    jars = [{"player": controls.players[0], "x": W / 2, "score": 0, "lives": settings.LIVES, "hurt": 0}]
    bugs, two = [], controls.players[1]
    for frame in range(settings.SECONDS * 60):
        controls.update(pygame.event.get())
        if controls.quit:
            break
        if len(jars) == 1 and (two.x or two.pressed("a")):
            jars.append({"player": two, "x": W / 2, "score": 0, "lives": settings.LIVES, "hurt": 0})
        for jar in jars:
            speed = settings.DASH_SPEED if jar["player"].held("a") else settings.PLAYER_SPEED
            jar["x"] = max(12, min(W - 12, jar["x"] + jar["player"].x * speed))
            jar["hurt"] = max(0, jar["hurt"] - 1)

        if frame % settings.BUG_EVERY == 0:
            wasp = random.randrange(100) < settings.WASP_CHANCE
            bugs.append({"x": random.randint(14, W - 14), "y": -8, "wasp": wasp})
        for bug in bugs[:]:
            bug["y"] += settings.WASP_SPEED if bug["wasp"] else settings.FIREFLY_SPEED
            bug["x"] += math.sin(bug["y"] / 12) * 0.8
            if bug["y"] > H:
                bugs.remove(bug)
            # the closest jar gets it
            for jar in sorted(jars, key=lambda jar: abs(bug["x"] - jar["x"])):
                if jar["lives"] > 0 and abs(bug["x"] - jar["x"]) < 15 and 138 < bug["y"] < 164:
                    if not bug["wasp"]:
                        jar["score"] += 1
                    elif jar["hurt"]:
                        continue
                    else:
                        jar["lives"] -= 1
                        jar["hurt"] = 60
                    bugs.remove(bug)
                    break
        if all(jar["lives"] <= 0 for jar in jars):
            break

        draw_background()
        for bug in bugs:
            draw_bug(bug)
        for jar, color in zip(jars, (GLASS, PINK)):
            if jar["lives"] > 0:
                draw_jar(jar["x"], jar["hurt"], color)
        write(f"Time {settings.SECONDS - frame // 60}", small, W // 2, 4)
        if len(jars) == 1:
            write(f"Score {jars[0]['score']}", small, 34, 4)
            write(f"Lives {jars[0]['lives']}", small, W - 34, 4)
            if two.connected:
                write("Player 2: move to join!", small, W // 2, 18, PINK)
        else:
            for jar, color, middle in zip(jars, (GLASS, PINK), (52, W - 52)):
                write(f"Score {jar['score']}  Lives {jar['lives']}", small, middle, 4, color)
        write(f"FPS {clock.get_fps():.0f}", small, W - 26, H - 12)
        pygame.display.flip()
        clock.tick(60)
    return [jar["score"] for jar in jars]


best = load_best()
playing = show_message("Firefly Catch", ["Catch fireflies, dodge wasps", "Hold A to dash", "", f"Best: {best}", "A: start   B: leave"])
while playing:
    scores = play_round()
    if controls.quit:
        break
    score = max(scores)
    title = "New best!" if score > best else "Nice catching!"
    caught = f"You caught {score}"
    if len(scores) == 2:
        caught = f"Player 1: {scores[0]}   Player 2: {scores[1]}"
        title = "It's a tie!" if scores[0] == scores[1] else f"Player {1 if scores[0] > scores[1] else 2} wins!"
    if score > best:
        best = score
        save_file.write_text(str(best))
    playing = show_message(title, [caught, f"Best: {best}", "", "A: play again   B: leave"])
pygame.quit()
