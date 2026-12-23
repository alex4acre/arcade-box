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
GLOW, WASP, GLASS, WHITE = (255, 232, 110), (240, 120, 40), (170, 210, 230), (245, 245, 235)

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


def draw_jar(x, hurt):
    if hurt % 8 < 4:
        pygame.draw.rect(screen, GLASS, (x - 10, 146, 20, 20), 2, border_radius=4)
        pygame.draw.rect(screen, GLASS, (x - 12, 143, 24, 4), border_radius=2)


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
    x, score, lives, hurt, bugs = W / 2, 0, settings.LIVES, 0, []
    for frame in range(settings.SECONDS * 60):
        controls.update(pygame.event.get())
        if controls.quit:
            break
        speed = settings.DASH_SPEED if controls.held("a") else settings.PLAYER_SPEED
        x = max(12, min(W - 12, x + controls.x * speed))
        hurt = max(0, hurt - 1)

        if frame % settings.BUG_EVERY == 0:
            wasp = random.randrange(100) < settings.WASP_CHANCE
            bugs.append({"x": random.randint(14, W - 14), "y": -8, "wasp": wasp})
        for bug in bugs[:]:
            bug["y"] += settings.WASP_SPEED if bug["wasp"] else settings.FIREFLY_SPEED
            bug["x"] += math.sin(bug["y"] / 12) * 0.8
            if abs(bug["x"] - x) < 15 and 138 < bug["y"] < 164:
                if not bug["wasp"]:
                    score += 1
                    bugs.remove(bug)
                elif not hurt:
                    lives -= 1
                    hurt = 60
                    bugs.remove(bug)
            elif bug["y"] > H:
                bugs.remove(bug)
        if lives <= 0:
            break

        draw_background()
        for bug in bugs:
            draw_bug(bug)
        draw_jar(x, hurt)
        write(f"Score {score}", small, 34, 4)
        write(f"Time {settings.SECONDS - frame // 60}", small, W // 2, 4)
        write(f"Lives {lives}", small, W - 34, 4)
        write(f"FPS {clock.get_fps():.0f}", small, W - 26, H - 12)
        pygame.display.flip()
        clock.tick(60)
    return score


best = load_best()
playing = show_message("Firefly Catch", ["Catch fireflies, dodge wasps", "Hold A to dash", "", f"Best: {best}", "A: start   B: leave"])
while playing:
    score = play_round()
    if controls.quit:
        break
    title = "New best!" if score > best else "Nice catching!"
    if score > best:
        best = score
        save_file.write_text(str(best))
    playing = show_message(title, [f"You caught {score}", f"Best: {best}", "", "A: play again   B: leave"])
pygame.quit()
