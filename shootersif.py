# main.py
# Единый файл игры: все модули соединены внутри.
# Запуск: python main.py
# Зависимости: pygame==2.5.2, numpy

import pygame
import numpy as np
import math
import random
import json
import os
import sys
from pygame.math import Vector2

# ============================================================
# НАСТРОЙКИ
# ============================================================

pygame.mixer.pre_init(44100, -16, 2, 512)
pygame.init()
try:
    pygame.mixer.init()
except Exception:
    pass

WIDTH, HEIGHT = 1280, 720
FPS = 60

BG_COLOR = (15, 18, 28)
GRID_COLOR = (30, 36, 50)
WHITE = (235, 240, 255)
GRAY = (120, 130, 150)
DARK_GRAY = (55, 60, 75)
RED = (240, 70, 70)
ORANGE = (255, 150, 50)
YELLOW = (255, 225, 80)
BLUE = (80, 160, 255)
GREEN = (80, 220, 120)
PURPLE = (190, 80, 230)
CYAN = (80, 230, 230)

SAVE_FILE = "save.json"

# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

_font_cache = {}

def get_font(size):
    """Возвращает кэшированный шрифт нужного размера."""
    if size not in _font_cache:
        _font_cache[size] = pygame.font.SysFont(None, size)
    return _font_cache[size]


def draw_text(surface, text, size, color, x, y, center=False):
    """Рисует текст и возвращает прямоугольник."""
    font = get_font(size)
    image = font.render(str(text), True, color)
    rect = image.get_rect()
    if center:
        rect.center = (x, y)
    else:
        rect.topleft = (x, y)
    surface.blit(image, rect)
    return rect


def clamp(value, min_value, max_value):
    """Ограничивает значение диапазоном."""
    return max(min_value, min(max_value, value))


def rotate_vector(vec, angle_rad):
    """Поворачивает Vector2 на угол в радианах."""
    ca = math.cos(angle_rad)
    sa = math.sin(angle_rad)
    return Vector2(vec.x * ca - vec.y * sa, vec.x * sa + vec.y * ca)


def draw_grid(surface):
    """Рисует тёмную сетку на фоне."""
    surface.fill(BG_COLOR)
    for x in range(0, WIDTH, 40):
        pygame.draw.line(surface, GRID_COLOR, (x, 0), (x, HEIGHT), 1)
    for y in range(0, HEIGHT, 40):
        pygame.draw.line(surface, GRID_COLOR, (0, y), (WIDTH, y), 1)


def draw_bar(surface, x, y, w, h, value, maximum, color, label=""):
    """Рисует полоску ресурса."""
    pygame.draw.rect(surface, (35, 40, 55), (x, y, w, h), border_radius=5)
    pct = clamp(value / maximum, 0.0, 1.0) if maximum > 0 else 0.0
    if pct > 0:
        pygame.draw.rect(surface, color, (x, y, int(w * pct), h), border_radius=5)
    pygame.draw.rect(surface, (90, 100, 125), (x, y, w, h), 1, border_radius=5)
    if label:
        draw_text(surface, label, 18, WHITE, x + 8, y + h // 2 - 9)


# ============================================================
# ПРОЦЕДУРНЫЕ ЗВУКИ
# ============================================================

def make_sound(freq=440, duration=0.1, volume=0.3, kind="sin", noise=0.0):
    """Генерирует звук через numpy и pygame.mixer."""
    if not pygame.mixer.get_init():
        return None
    try:
        sample_rate = 44100
        n = max(1, int(sample_rate * duration))
        t = np.linspace(0, duration, n, False)

        if kind == "sin":
            wave = np.sin(2 * np.pi * freq * t)
        elif kind == "square":
            wave = np.sign(np.sin(2 * np.pi * freq * t))
        elif kind == "saw":
            wave = 2 * (t * freq - np.floor(0.5 + t * freq))
        elif kind == "noise":
            wave = np.random.uniform(-1, 1, n)
        else:
            wave = np.sin(2 * np.pi * freq * t)

        if noise > 0:
            wave = wave + noise * np.random.uniform(-1, 1, n)

        envelope = np.exp(-t * 8)
        wave = wave * envelope * volume
        data = (wave * 32767).astype(np.int16)
        stereo = np.ascontiguousarray(np.column_stack((data, data)))
        return pygame.sndarray.make_sound(stereo)
    except Exception:
        return None


class SoundBank:
    """Набор процедурно сгенерированных звуков."""

    def __init__(self):
        self.shoot = make_sound(620, 0.07, 0.25, "square", 0.05)
        self.explosion = make_sound(80, 0.45, 0.45, "noise", 0.8)
        self.hit = make_sound(950, 0.05, 0.18, "square", 0.02)
        self.hurt = make_sound(180, 0.18, 0.35, "saw", 0.1)
        self.pickup = make_sound(1200, 0.12, 0.25, "sin", 0.0)
        self.reload = make_sound(320, 0.08, 0.2, "square", 0.0)

    def play(self, name):
        """Проигрывает звук по имени, если он есть."""
        sound = getattr(self, name, None)
        if sound is not None:
            try:
                sound.play()
            except Exception:
                pass


# ============================================================
# ЧАСТИЦЫ
# ============================================================

class Particle:
    """Частица для визуальных эффектов."""

    def __init__(self, pos, color):
        self.pos = Vector2(pos)
        angle = random.uniform(0, math.tau)
        speed = random.uniform(40, 220)
        self.vel = Vector2(math.cos(angle), math.sin(angle)) * speed
        self.life = random.uniform(0.2, 0.6)
        self.max_life = self.life
        self.color = color
        self.radius = random.randint(2, 5)

    def update(self, dt):
        self.pos += self.vel * dt
        self.vel *= 0.94
        self.life -= dt

    def draw(self, surface):
        if self.life > 0:
            pygame.draw.circle(surface, self.color, (int(self.pos.x), int(self.pos.y)), self.radius)


def spawn_particles(particles, pos, color, count=10):
    """Создаёт набор частиц в точке."""
    for _ in range(count):
        particles.append(Particle(pos, color))


# ============================================================
# ОРУЖИЕ
# ============================================================

class Bullet:
    """Пуля игрока или врага."""

    def __init__(self, pos, vel, damage, owner="player", radius=4,
                 color=YELLOW, explosive=False, blast_radius=0, blast_damage=0,
                 lifetime=2.0):
        self.pos = Vector2(pos)
        self.vel = Vector2(vel)
        self.damage = damage
        self.owner = owner
        self.radius = radius
        self.color = color
        self.explosive = explosive
        self.blast_radius = blast_radius
        self.blast_damage = blast_damage
        self.lifetime = lifetime

    def update(self, dt):
        self.pos += self.vel * dt
        self.lifetime -= dt

    def draw(self, surface):
        if self.explosive:
            pygame.draw.circle(surface, ORANGE, (int(self.pos.x), int(self.pos.y)), self.radius + 2)
            pygame.draw.circle(surface, YELLOW, (int(self.pos.x), int(self.pos.y)), self.radius)
        else:
            pygame.draw.circle(surface, self.color, (int(self.pos.x), int(self.pos.y)), self.radius)


class Explosion:
    """Визуальный взрыв."""

    def __init__(self, pos, radius):
        self.pos = Vector2(pos)
        self.max_radius = radius
        self.duration = 0.35
        self.timer = self.duration

    def update(self, dt):
        self.timer -= dt

    def draw(self, surface):
        if self.timer > 0:
            progress = 1.0 - self.timer / self.duration
            r = max(1, int(self.max_radius * progress))
            pygame.draw.circle(surface, ORANGE, (int(self.pos.x), int(self.pos.y)), r, 3)
            pygame.draw.circle(surface, YELLOW, (int(self.pos.x), int(self.pos.y)), max(1, r // 2), 2)


class Weapon:
    """Базовый класс оружия."""

    def __init__(self, name, base_damage, base_firerate, base_mag,
                 reload_time, reserve, color=YELLOW, bullet_speed=900):
        self.name = name
        self.base_damage = base_damage
        self.base_firerate = base_firerate
        self.base_mag = base_mag
        self.reload_time = reload_time
        self.reserve = reserve
        self.color = color
        self.bullet_speed = bullet_speed

        self.ammo_in_mag = base_mag
        self.cooldown = 0.0
        self.reloading = False
        self.reload_timer = 0.0

        self.upg_damage = 0
        self.upg_firerate = 0
        self.upg_mag = 0

    def damage(self):
        """Текущий урон с учётом апгрейдов."""
        return self.base_damage * (1.0 + 0.20 * self.upg_damage)

    def firerate(self):
        """Текущая скорострельность с учётом апгрейдов."""
        return self.base_firerate * (1.0 + 0.15 * self.upg_firerate)

    def max_mag(self):
        """Текущий размер магазина."""
        return self.base_mag + 4 * self.upg_mag

    def update(self, dt):
        """Обновляет кулдаун и перезарядку."""
        if self.cooldown > 0:
            self.cooldown -= dt
        if self.reloading:
            self.reload_timer -= dt
            if self.reload_timer <= 0:
                self.finish_reload()

    def start_reload(self):
        """Начинает перезарядку."""
        if self.reloading:
            return False
        if self.ammo_in_mag >= self.max_mag():
            return False
        if self.reserve is not None and self.reserve <= 0:
            return False
        self.reloading = True
        self.reload_timer = self.reload_time
        return True

    def finish_reload(self):
        """Завершает перезарядку."""
        need = self.max_mag() - self.ammo_in_mag
        if self.reserve is None:
            self.ammo_in_mag = self.max_mag()
        else:
            take = min(need, self.reserve)
            self.ammo_in_mag += take
            self.reserve -= take
        self.reloading = False
        self.reload_timer = 0.0

    def can_shoot(self):
        """Может ли оружие выстрелить."""
        return self.cooldown <= 0 and not self.reloading and self.ammo_in_mag > 0

    def shoot(self, origin, target, bullets, owner="player",
              damage_mult=1.0, firerate_mult=1.0):
        """Пытается выстрелить. Возвращает True при успехе."""
        if not self.can_shoot():
            return False

        self.ammo_in_mag -= 1
        self.cooldown = 1.0 / max(0.01, self.firerate() * firerate_mult)

        direction = Vector2(target) - Vector2(origin)
        if direction.length_squared() == 0:
            direction = Vector2(1, 0)
        direction = direction.normalize()

        self.spawn_bullets(Vector2(origin), direction, bullets, owner, damage_mult)
        return True

    def spawn_bullets(self, origin, direction, bullets, owner, damage_mult):
        """Создаёт пули. Переопределяется наследниками."""
        bullets.append(Bullet(
            origin,
            direction * self.bullet_speed,
            self.damage() * damage_mult,
            owner,
            4,
            self.color
        ))


class Pistol(Weapon):
    """Базовый пистолет с бесконечным запасом патронов."""

    def __init__(self):
        super().__init__("Пистолет", 18, 4.0, 12, 1.0, None, YELLOW, 900)


class Shotgun(Weapon):
    """Дробовик: веер пуль, высокий урон вблизи."""

    def __init__(self):
        super().__init__("Дробовик", 12, 1.5, 6, 1.8, 30, ORANGE, 850)
        self.pellets = 6
        self.spread = 0.28

    def spawn_bullets(self, origin, direction, bullets, owner, damage_mult):
        for _ in range(self.pellets):
            angle = random.uniform(-self.spread, self.spread)
            d = rotate_vector(direction, angle)
            bullets.append(Bullet(
                origin,
                d * self.bullet_speed,
                self.damage() * damage_mult,
                owner,
                3,
                self.color
            ))


class AssaultRifle(Weapon):
    """Автомат: быстрая стрельба, средний урон."""

    def __init__(self):
        super().__init__("Автомат", 10, 10.0, 30, 1.5, 120, CYAN, 1000)

    def spawn_bullets(self, origin, direction, bullets, owner, damage_mult):
        angle = random.uniform(-0.04, 0.04)
        d = rotate_vector(direction, angle)
        bullets.append(Bullet(
            origin,
            d * self.bullet_speed,
            self.damage() * damage_mult,
            owner,
            3,
            self.color
        ))


class RocketLauncher(Weapon):
    """Ракетница: медленная, взрыв по площади."""

    def __init__(self):
        super().__init__("Ракетница", 45, 0.7, 4, 2.4, 16, ORANGE, 520)
        self.blast_radius = 95

    def spawn_bullets(self, origin, direction, bullets, owner, damage_mult):
        bullets.append(Bullet(
            origin,
            direction * self.bullet_speed,
            self.damage() * 0.45 * damage_mult,
            owner,
            6,
            ORANGE,
            explosive=True,
            blast_radius=self.blast_radius,
            blast_damage=self.damage() * 1.6 * damage_mult
        ))


# ============================================================
# ИГРОК
# ============================================================

class Player:
    """Игрок: HP, броня, деньги, опыт, 4 слота оружия, прокачка."""

    def __init__(self, x, y):
        self.pos = Vector2(x, y)
        self.radius = 16
        self.hp = 100
        self.armor = 0
        self.money = 0
        self.xp = 0
        self.level = 1

        self.weapons = [Pistol(), Shotgun(), AssaultRifle(), RocketLauncher()]
        self.weapon_index = 0

        self.upgrades = {
            "hp": 0,
            "speed": 0,
            "damage": 0,
            "firerate": 0
        }

    @property
    def max_hp(self):
        """Максимальное HP с учётом прокачки."""
        return 100 + 20 * self.upgrades["hp"]

    @property
    def speed(self):
        """Скорость движения с учётом прокачки."""
        return 240 * (1.0 + 0.06 * self.upgrades["speed"])

    @property
    def damage_mult(self):
        """Множитель урона игрока."""
        return 1.0 + 0.10 * self.upgrades["damage"]

    @property
    def firerate_mult(self):
        """Множитель скорострельности игрока."""
        return 1.0 + 0.10 * self.upgrades["firerate"]

    def current_weapon(self):
        """Текущее оружие."""
        return self.weapons[self.weapon_index]

    def update_movement(self, dt, keys):
        """Движение в 8 направлениях."""
        mx = 0
        my = 0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            mx -= 1
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            mx += 1
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            my -= 1
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            my += 1

        move = Vector2(mx, my)
        if move.length_squared() > 0:
            move = move.normalize()
            self.pos += move * self.speed * dt
            self.pos.x = clamp(self.pos.x, self.radius, WIDTH - self.radius)
            self.pos.y = clamp(self.pos.y, self.radius, HEIGHT - self.radius)

    def shoot(self, target, bullets):
        """Стреляет из текущего оружия."""
        weapon = self.current_weapon()
        return weapon.shoot(
            self.pos,
            target,
            bullets,
            "player",
            self.damage_mult,
            self.firerate_mult
        )

    def take_damage(self, amount):
        """Получает урон с учётом брони."""
        reduction = 0.0
        if self.armor > 0:
            reduction = min(0.6, self.armor / 200.0)
            self.armor = max(0, self.armor - amount * 0.25)
        self.hp -= amount * (1.0 - reduction)
        if self.hp < 0:
            self.hp = 0

    def add_money(self, amount):
        """Добавляет деньги."""
        self.money += int(amount)

    def add_xp(self, amount):
        """Добавляет опыт."""
        self.xp += int(amount)

    def draw(self, surface):
        """Рисует игрока: синий круг с указателем направления."""
        pygame.draw.circle(surface, (30, 80, 160), (int(self.pos.x), int(self.pos.y)), self.radius + 4)
        pygame.draw.circle(surface, BLUE, (int(self.pos.x), int(self.pos.y)), self.radius)
        pygame.draw.circle(surface, WHITE, (int(self.pos.x), int(self.pos.y)), self.radius, 2)

        mouse = pygame.mouse.get_pos()
        direction = Vector2(mouse) - self.pos
        if direction.length_squared() > 0:
            direction = direction.normalize()
            end = self.pos + direction * (self.radius + 12)
            pygame.draw.line(surface, WHITE, self.pos, end, 3)


# ============================================================
# ВРАГИ
# ============================================================

class Enemy:
    """Базовый враг."""

    def __init__(self, pos, radius, hp, speed, color, money, contact_damage):
        self.pos = Vector2(pos)
        self.radius = radius
        self.hp = hp
        self.max_hp = hp
        self.speed = speed
        self.color = color
        self.money = money
        self.contact_damage = contact_damage
        self.hit_flash = 0.0
        self.contact_cd = 0.0

    def common_update(self, dt, player):
        """Общее обновление врага."""
        self.hit_flash = max(0.0, self.hit_flash - dt)
        self.contact_cd = max(0.0, self.contact_cd - dt)

        dist = self.pos.distance_to(player.pos)
        if dist < self.radius + player.radius and self.contact_cd <= 0:
            player.take_damage(self.contact_damage)
            self.contact_cd = 0.8

    def take_damage(self, amount, particles):
        """Получает урон и создаёт частицы."""
        self.hp -= amount
        self.hit_flash = 0.12
        spawn_particles(particles, self.pos, self.color, 8)

    def update(self, dt, player, bullets, enemies, sounds):
        """Обновление врага. Переопределяется."""
        self.common_update(dt, player)

    def draw(self, surface):
        """Рисует врага и полоску HP."""
        color = WHITE if self.hit_flash > 0 else self.color
        pygame.draw.circle(surface, color, (int(self.pos.x), int(self.pos.y)), self.radius)
        pygame.draw.circle(surface, (20, 20, 30), (int(self.pos.x), int(self.pos.y)), self.radius, 2)

        if self.hp < self.max_hp:
            w = self.radius * 2
            x = int(self.pos.x - self.radius)
            y = int(self.pos.y - self.radius - 10)
            draw_bar(surface, x, y, w, 5, self.hp, self.max_hp, RED)


class Slime(Enemy):
    """Медленный слабый враг, преследует игрока."""

    def __init__(self, level=1):
        hp = 35 + level * 15
        super().__init__(
            (0, 0),
            14 + min(6, level),
            hp,
            90 + level * 8,
            (240, 90, 90),
            12 + level * 4,
            10 + level * 2
        )

    def update(self, dt, player, bullets, enemies, sounds):
        self.common_update(dt, player)
        direction = player.pos - self.pos
        if direction.length_squared() > 1:
            self.pos += direction.normalize() * self.speed * dt


class Shooter(Enemy):
    """Держит дистанцию и стреляет пулями."""

    def __init__(self, level=1):
        hp = 45 + level * 18
        super().__init__(
            (0, 0),
            15,
            hp,
            130,
            (255, 160, 60),
            18 + level * 5,
            12 + level * 2
        )
        self.shoot_cd = random.uniform(1.0, 2.0)

    def update(self, dt, player, bullets, enemies, sounds):
        self.common_update(dt, player)

        to_player = player.pos - self.pos
        dist = to_player.length()
        direction = to_player.normalize() if dist > 1 else Vector2(1, 0)

        if dist < 220:
            self.pos -= direction * self.speed * dt
        elif dist > 340:
            self.pos += direction * self.speed * dt
        else:
            side = Vector2(-direction.y, direction.x)
            self.pos += side * self.speed * 0.45 * dt

        self.pos.x = clamp(self.pos.x, self.radius, WIDTH - self.radius)
        self.pos.y = clamp(self.pos.y, self.radius, HEIGHT - self.radius)

        self.shoot_cd -= dt
        if self.shoot_cd <= 0 and dist < 600:
            self.shoot_cd = random.uniform(1.2, 1.9)
            bullets.append(Bullet(
                self.pos,
                direction * 330,
                8 + 2,
                "enemy",
                4,
                (255, 80, 80)
            ))
            sounds.play("shoot")


class Boss(Enemy):
    """Босс с тремя фазами атак."""

    def __init__(self, level=1):
        hp = 700 + level * 250
        super().__init__(
            (WIDTH // 2, 130),
            42,
            hp,
            65,
            (200, 70, 230),
            250 + level * 80,
            25 + level * 3
        )
        self.phase = 1
        self.attack_cd = 1.5
        self.dash_cd = 2.5
        self.dash_timer = 0.0
        self.dash_dir = Vector2(1, 0)
        self.spawn_cd = 4.0

    def update(self, dt, player, bullets, enemies, sounds):
        self.common_update(dt, player)

        hp_ratio = self.hp / self.max_hp
        if hp_ratio > 0.66:
            self.phase = 1
        elif hp_ratio > 0.33:
            self.phase = 2
        else:
            self.phase = 3

        to_player = player.pos - self.pos
        dist = to_player.length()
        direction = to_player.normalize() if dist > 1 else Vector2(1, 0)

        if self.phase == 1:
            self.pos += direction * self.speed * dt
            self.attack_cd -= dt
            if self.attack_cd <= 0:
                self.attack_cd = 1.3
                base_angle = math.atan2(direction.y, direction.x)
                for i in range(7):
                    a = base_angle + (i - 3) * 0.18
                    d = Vector2(math.cos(a), math.sin(a))
                    bullets.append(Bullet(self.pos, d * 300, 10 + 2, "enemy", 5, (255, 100, 100)))
                sounds.play("shoot")

        elif self.phase == 2:
            self.dash_cd -= dt
            if self.dash_timer > 0:
                self.dash_timer -= dt
                self.pos += self.dash_dir * 460 * dt
                self.pos.x = clamp(self.pos.x, self.radius, WIDTH - self.radius)
                self.pos.y = clamp(self.pos.y, self.radius, HEIGHT - self.radius)
            else:
                self.pos += direction * self.speed * 0.7 * dt
                if self.dash_cd <= 0:
                    self.dash_cd = 2.5
                    self.dash_timer = 0.5
                    self.dash_dir = direction

            self.attack_cd -= dt
            if self.attack_cd <= 0:
                self.attack_cd = 1.8
                bullets.append(Bullet(self.pos, direction * 380, 12, "enemy", 6, (255, 120, 120)))
                sounds.play("shoot")

        else:
            self.pos += direction * self.speed * 0.9 * dt
            self.attack_cd -= dt
            self.spawn_cd -= dt

            if self.attack_cd <= 0:
                self.attack_cd = 1.1
                base_angle = math.atan2(direction.y, direction.x)
                for i in range(9):
                    a = base_angle + (i - 4) * 0.16
                    d = Vector2(math.cos(a), math.sin(a))
                    bullets.append(Bullet(self.pos, d * 320, 11 + 2, "enemy", 5, (255, 90, 90)))
                sounds.play("shoot")

            if self.spawn_cd <= 0 and len(enemies) < 8:
                self.spawn_cd = 3.5
                for _ in range(2):
                    minion = Slime(max(1, self.max_hp // 500))
                    minion.pos = self.pos + Vector2(random.uniform(-70, 70), random.uniform(-70, 70))
                    enemies.append(minion)


# ============================================================
# УРОВНИ И ВОЛНЫ
# ============================================================

class LevelManager:
    """Управляет волнами, боссами и переходом между уровнями."""

    def __init__(self):
        self.level = 1
        self.wave = 0
        self.max_waves = 3
        self.state = "waves"
        self.boss = None

    def random_spawn_pos(self):
        """Случайная точка на краю экрана."""
        side = random.randint(0, 3)
        if side == 0:
            return Vector2(random.randint(40, WIDTH - 40), 40)
        if side == 1:
            return Vector2(WIDTH - 40, random.randint(40, HEIGHT - 40))
        if side == 2:
            return Vector2(random.randint(40, WIDTH - 40), HEIGHT - 40)
        return Vector2(40, random.randint(40, HEIGHT - 40))

    def start_level(self, level, game):
        """Начинает новый уровень."""
        self.level = level
        self.wave = 1
        self.state = "waves"
        self.boss = None
        game.enemies.clear()
        game.bullets.clear()
        game.explosions.clear()
        game.particles.clear()
        self.spawn_wave(game)

    def spawn_wave(self, game):
        """Спавнит волну врагов."""
        count = 2 + self.level + self.wave
        for _ in range(count):
            if random.random() < max(0.25, 0.65 - self.level * 0.06):
                enemy = Shooter(self.level)
            else:
                enemy = Slime(self.level)
            enemy.pos = self.random_spawn_pos()
            game.enemies.append(enemy)

    def spawn_boss(self, game):
        """Спавнит босса."""
        self.boss = Boss(self.level)
        game.enemies.append(self.boss)

    def update(self, dt, game):
        """Обновляет логику уровня."""
        if self.state == "waves":
            if not game.enemies:
                if self.wave < self.max_waves:
                    self.wave += 1
                    self.spawn_wave(game)
                else:
                    self.spawn_boss(game)
                    self.state = "boss"

        elif self.state == "boss":
            if self.boss is not None and self.boss.hp <= 0:
                self.state = "complete"
                game.level_complete = True


# ============================================================
# ИГРА
# ============================================================

class Game:
    """Основной класс игры."""

    def __init__(self):
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("Arena Shooter")
        self.clock = pygame.time.Clock()
        self.world = pygame.Surface((WIDTH, HEIGHT))
        self.sounds = SoundBank()

        self.state = "MENU"
        self.running = True
        self.player = None
        self.enemies = []
        self.bullets = []
        self.explosions = []
        self.particles = []
        self.level_manager = None
        self.level_complete = False
        self.shake = 0.0

        self.btn_new = pygame.Rect(WIDTH // 2 - 150, 300, 300, 52)
        self.btn_continue = pygame.Rect(WIDTH // 2 - 150, 370, 300, 52)
        self.btn_exit = pygame.Rect(WIDTH // 2 - 150, 440, 300, 52)

        self.btn_resume = pygame.Rect(WIDTH // 2 - 150, 300, 300, 52)
        self.btn_pause_menu = pygame.Rect(WIDTH // 2 - 150, 370, 300, 52)

        self.btn_restart = pygame.Rect(WIDTH // 2 - 150, 340, 300, 52)
        self.btn_gameover_menu = pygame.Rect(WIDTH // 2 - 150, 410, 300, 52)

    # ---------- СОХРАНЕНИЕ ----------

    def save_game(self):
        """Сохраняет прогресс в save.json с обработкой ошибок."""
        if not self.player or not self.level_manager:
            return
        data = {
            "level": self.level_manager.level,
            "money": self.player.money,
            "upgrades": self.player.upgrades,
            "weapons": []
        }
        for w in self.player.weapons:
            data["weapons"].append({
                "upg_damage": w.upg_damage,
                "upg_firerate": w.upg_firerate,
                "upg_mag": w.upg_mag
            })
        try:
            with open(SAVE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print("Ошибка сохранения:", e)

    def load_game(self):
        """Загружает save.json. При ошибке начинает новую игру."""
        try:
            with open(SAVE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.new_game()
            self.player.money = int(data.get("money", 0))
            upgrades = data.get("upgrades", {})
            for key in self.player.upgrades:
                self.player.upgrades[key] = int(upgrades.get(key, 0))
            self.player.hp = self.player.max_hp

            weapons_data = data.get("weapons", [])
            for i, wd in enumerate(weapons_data[:4]):
                w = self.player.weapons[i]
                w.upg_damage = int(wd.get("upg_damage", 0))
                w.upg_firerate = int(wd.get("upg_firerate", 0))
                w.upg_mag = int(wd.get("upg_mag", 0))
                w.ammo_in_mag = w.max_mag()

            level = int(data.get("level", 1))
            level = clamp(level, 1, 5)
            self.level_manager.start_level(level, self)
            self.state = "PLAY"
        except Exception as e:
            print("Ошибка загрузки, начинаем новую игру:", e)
            self.new_game()

    # ---------- НОВАЯ ИГРА ----------

    def new_game(self):
        """Начинает новую игру."""
        self.player = Player(WIDTH // 2, HEIGHT // 2)
        self.enemies = []
        self.bullets = []
        self.explosions = []
        self.particles = []
        self.level_complete = False
        self.shake = 0.0
        self.level_manager = LevelManager()
        self.level_manager.start_level(1, self)
        self.state = "PLAY"

    # ---------- МАГАЗИН ----------

    def player_upgrade_cost(self, stat):
        """Стоимость прокачки игрока."""
        bases = {"hp": 50, "speed": 75, "damage": 100, "firerate": 100}
        return bases[stat] + self.player.upgrades[stat] * 40

    def weapon_upgrade_cost(self, weapon, stat):
        """Стоимость апгрейда оружия."""
        bases = {"damage": 80, "firerate": 70, "mag": 60}
        level = getattr(weapon, "upg_" + stat)
        return bases[stat] + level * 40

    def shop_buttons(self):
        """Возвращает список кнопок магазина."""
        items = []
        if not self.player:
            return items

        x = 60
        y = 170
        player_items = [
            ("hp", "HP +20"),
            ("speed", "Скорость +6%"),
            ("damage", "Урон +10%"),
            ("firerate", "Скорострельность +10%")
        ]
        for stat, label in player_items:
            cost = self.player_upgrade_cost(stat)
            rect = pygame.Rect(x, y, 260, 42)
            items.append((rect, stat, f"{label} — {cost}$", cost))
            y += 52

        weapon_stats = [
            ("damage", "Урон +20%"),
            ("firerate", "Скорострельность +15%"),
            ("mag", "Магазин +4")
        ]
        for i, weapon in enumerate(self.player.weapons):
            x = 360 + i * 220
            y = 220
            for stat, label in weapon_stats:
                cost = self.weapon_upgrade_cost(weapon, stat)
                rect = pygame.Rect(x, y, 200, 42)
                items.append((rect, f"w{i}_{stat}", f"{label} — {cost}$", cost))
                y += 52

        items.append((pygame.Rect(WIDTH // 2 - 150, HEIGHT - 80, 300, 50),
                      "continue", "Продолжить", 0))
        return items

    def buy(self, key):
        """Покупка апгрейда."""
        if not self.player:
            return

        if key in self.player.upgrades:
            cost = self.player_upgrade_cost(key)
            if self.player.money >= cost:
                self.player.money -= cost
                self.player.upgrades[key] += 1
                if key == "hp":
                    self.player.hp = self.player.max_hp
                self.sounds.play("pickup")
            return

        if key.startswith("w"):
            parts = key.split("_")
            if len(parts) != 2:
                return
            try:
                idx = int(parts[0][1:])
                stat = parts[1]
            except Exception:
                return
            if 0 <= idx < len(self.player.weapons) and stat in ("damage", "firerate", "mag"):
                weapon = self.player.weapons[idx]
                cost = self.weapon_upgrade_cost(weapon, stat)
                if self.player.money >= cost:
                    self.player.money -= cost
                    setattr(weapon, "upg_" + stat, getattr(weapon, "upg_" + stat) + 1)
                    if stat == "mag":
                        weapon.ammo_in_mag = weapon.max_mag()
                    self.sounds.play("pickup")

    def continue_after_shop(self):
        """Переход к следующему уровню или в меню после 5-го."""
        if not self.level_manager:
            self.state = "MENU"
            return
        if self.level_manager.level < 5:
            self.player.pos = Vector2(WIDTH // 2, HEIGHT // 2)
            self.level_manager.start_level(self.level_manager.level + 1, self)
            self.state = "PLAY"
            self.save_game()
        else:
            self.state = "MENU"
            self.save_game()

    # ---------- СОБЫТИЯ ----------

    def handle_events(self):
        """Обрабатывает все события pygame."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False

            elif event.type == pygame.KEYDOWN:
                if self.state == "PLAY":
                    if event.key == pygame.K_ESCAPE or event.key == pygame.K_TAB:
                        self.state = "PAUSE"
                    elif event.key == pygame.K_r:
                        if self.player.current_weapon().start_reload():
                            self.sounds.play("reload")
                    elif event.key == pygame.K_1:
                        self.player.weapon_index = 0
                    elif event.key == pygame.K_2:
                        self.player.weapon_index = 1
                    elif event.key == pygame.K_3:
                        self.player.weapon_index = 2
                    elif event.key == pygame.K_4:
                        self.player.weapon_index = 3

                elif self.state == "PAUSE":
                    if event.key == pygame.K_ESCAPE:
                        self.state = "PLAY"

                elif self.state == "MENU":
                    if event.key == pygame.K_RETURN:
                        self.new_game()

                elif self.state == "GAMEOVER":
                    if event.key == pygame.K_RETURN:
                        self.new_game()

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = event.pos

                if self.state == "MENU":
                    if self.btn_new.collidepoint(pos):
                        self.new_game()
                    elif self.btn_continue.collidepoint(pos) and os.path.exists(SAVE_FILE):
                        self.load_game()
                    elif self.btn_exit.collidepoint(pos):
                        self.running = False

                elif self.state == "PAUSE":
                    if self.btn_resume.collidepoint(pos):
                        self.state = "PLAY"
                    elif self.btn_pause_menu.collidepoint(pos):
                        self.state = "MENU"

                elif self.state == "GAMEOVER":
                    if self.btn_restart.collidepoint(pos):
                        self.new_game()
                    elif self.btn_gameover_menu.collidepoint(pos):
                        self.state = "MENU"

                elif self.state == "SHOP":
                    for rect, key, label, cost in self.shop_buttons():
                        if rect.collidepoint(pos):
                            if key == "continue":
                                self.continue_after_shop()
                            else:
                                self.buy(key)
                            break

    # ---------- ОБНОВЛЕНИЕ ----------

    def update_play(self, dt):
        """Обновляет игровой мир."""
        if not self.player or not self.level_manager:
            return

        keys = pygame.key.get_pressed()
        self.player.update_movement(dt, keys)

        for w in self.player.weapons:
            w.update(dt)

        if pygame.mouse.get_pressed()[0] or keys[pygame.K_SPACE]:
            target = Vector2(pygame.mouse.get_pos())
            if self.player.shoot(target, self.bullets):
                self.sounds.play("shoot")
                spawn_particles(self.particles, self.player.pos, YELLOW, 3)

        for bullet in self.bullets[:]:
            bullet.update(dt)

            if bullet.lifetime <= 0:
                if bullet.explosive:
                    self.explode(bullet.pos, bullet.blast_radius, bullet.blast_damage, bullet.owner)
                if bullet in self.bullets:
                    self.bullets.remove(bullet)
                continue

            if (bullet.pos.x < -60 or bullet.pos.x > WIDTH + 60 or
                    bullet.pos.y < -60 or bullet.pos.y > HEIGHT + 60):
                if bullet.explosive:
                    self.explode(bullet.pos, bullet.blast_radius, bullet.blast_damage, bullet.owner)
                if bullet in self.bullets:
                    self.bullets.remove(bullet)

        self.handle_collisions()

        for enemy in self.enemies[:]:
            enemy.update(dt, self.player, self.bullets, self.enemies, self.sounds)

        self.cleanup_enemies()

        for ex in self.explosions[:]:
            ex.update(dt)
            if ex.timer <= 0:
                self.explosions.remove(ex)

        for p in self.particles[:]:
            p.update(dt)
            if p.life <= 0:
                self.particles.remove(p)

        self.shake = max(0.0, self.shake - dt * 45)

        self.level_manager.update(dt, self)

        if self.level_complete:
            self.level_complete = False
            self.save_game()
            self.state = "SHOP"

        if self.player.hp <= 0:
            self.state = "GAMEOVER"
            self.save_game()

    def handle_collisions(self):
        """Обрабатывает столкновения пуль."""
        for bullet in self.bullets[:]:
            if bullet.owner == "player":
                for enemy in self.enemies[:]:
                    if bullet.pos.distance_to(enemy.pos) < bullet.radius + enemy.radius:
                        enemy.take_damage(bullet.damage, self.particles)
                        if bullet.explosive:
                            self.explode(bullet.pos, bullet.blast_radius,
                                         bullet.blast_damage, bullet.owner)
                        if bullet in self.bullets:
                            self.bullets.remove(bullet)
                        self.sounds.play("hit")
                        break
            else:
                if self.player and bullet.pos.distance_to(self.player.pos) < bullet.radius + self.player.radius:
                    self.player.take_damage(bullet.damage)
                    self.sounds.play("hurt")
                    self.shake = max(self.shake, 8)
                    if bullet in self.bullets:
                        self.bullets.remove(bullet)

    def cleanup_enemies(self):
        """Удаляет мёртвых врагов и начисляет награду."""
        for enemy in self.enemies[:]:
            if enemy.hp <= 0:
                self.player.add_money(enemy.money)
                self.player.add_xp(enemy.money // 2)
                spawn_particles(self.particles, enemy.pos, enemy.color, 18)
                self.enemies.remove(enemy)

    def explode(self, pos, radius, damage, owner):
        """Создаёт взрыв и наносит урон по площади."""
        self.explosions.append(Explosion(pos, radius))
        spawn_particles(self.particles, pos, ORANGE, 30)
        self.shake = max(self.shake, 12)
        self.sounds.play("explosion")

        if owner == "player":
            for enemy in self.enemies[:]:
                dist = Vector2(pos).distance_to(enemy.pos)
                if dist < radius + enemy.radius:
                    mult = 1.0 - min(1.0, dist / max(1.0, radius)) * 0.5
                    enemy.take_damage(damage * mult, self.particles)

    # ---------- РИСОВАНИЕ ----------

    def draw_button(self, rect, text, enabled=True):
        """Рисует кнопку."""
        mouse = pygame.mouse.get_pos()
        hover = rect.collidepoint(mouse) and enabled
        color = (70, 90, 130) if hover else (45, 55, 80)
        if not enabled:
            color = (35, 38, 48)
        pygame.draw.rect(self.screen, color, rect, border_radius=8)
        pygame.draw.rect(self.screen, (100, 120, 160), rect, 2, border_radius=8)
        draw_text(self.screen, text, 28, WHITE if enabled else GRAY,
                  rect.centerx, rect.centery, center=True)

    def draw_menu(self):
        """Главное меню."""
        draw_grid(self.screen)
        draw_text(self.screen, "ARENA SHOOTER", 72, WHITE, WIDTH // 2, 160, center=True)
        draw_text(self.screen, "2D-арена, волны врагов, боссы и прокачка", 26, GRAY,
                  WIDTH // 2, 220, center=True)

        self.draw_button(self.btn_new, "Новая игра", True)
        self.draw_button(self.btn_continue, "Продолжить", os.path.exists(SAVE_FILE))
        self.draw_button(self.btn_exit, "Выход", True)

        draw_text(self.screen, "WASD — движение, ЛКМ/ПРОБЕЛ — стрельба, R — перезарядка",
                  20, GRAY, WIDTH // 2, HEIGHT - 60, center=True)

    def draw_hud(self):
        """HUD во время игры."""
        if not self.player:
            return

        draw_bar(self.screen, 20, 20, 260, 24, self.player.hp, self.player.max_hp, RED,
                 f"HP {int(self.player.hp)}/{self.player.max_hp}")
        draw_bar(self.screen, 20, 52, 200, 18, self.player.armor, 100, BLUE,
                 f"Броня {int(self.player.armor)}")

        draw_text(self.screen, f"Деньги: {self.player.money}$", 22, YELLOW, 20, 84)

        weapon = self.player.current_weapon()
        ammo = "∞" if weapon.reserve is None else str(weapon.reserve)
        reload_text = " ПЕРЕЗАРЯДКА" if weapon.reloading else ""
        draw_text(self.screen,
                  f"{weapon.name}: {weapon.ammo_in_mag}/{weapon.max_mag()} | запас {ammo}{reload_text}",
                  22, WHITE, 20, HEIGHT - 50)

        draw_text(self.screen,
                  f"Уровень {self.level_manager.level} | Волна {self.level_manager.wave}/{self.level_manager.max_waves}",
                  22, CYAN, WIDTH - 20, 24)

        if self.level_manager.state == "boss":
            draw_text(self.screen, "БОСС", 30, PURPLE, WIDTH // 2, 30, center=True)

    def draw_play(self):
        """Рисует игровой мир и HUD."""
        draw_grid(self.world)

        for p in self.particles:
            p.draw(self.world)
        for bullet in self.bullets:
            bullet.draw(self.world)
        for enemy in self.enemies:
            enemy.draw(self.world)
        for ex in self.explosions:
            ex.draw(self.world)
        if self.player:
            self.player.draw(self.world)

        self.screen.fill(BG_COLOR)
        ox = oy = 0
        if self.shake > 0:
            ox = random.randint(-int(self.shake), int(self.shake))
            oy = random.randint(-int(self.shake), int(self.shake))
        self.screen.blit(self.world, (ox, oy))
        self.draw_hud()

    def draw_pause(self):
        """Экран паузы."""
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        self.screen.blit(overlay, (0, 0))
        draw_text(self.screen, "ПАУЗА", 64, WHITE, WIDTH // 2, 200, center=True)
        self.draw_button(self.btn_resume, "Продолжить", True)
        self.draw_button(self.btn_pause_menu, "В меню", True)

    def draw_gameover(self):
        """Экран Game Over."""
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 170))
        self.screen.blit(overlay, (0, 0))
        draw_text(self.screen, "GAME OVER", 72, RED, WIDTH // 2, 220, center=True)
        draw_text(self.screen, f"Деньги: {self.player.money if self.player else 0}$",
                  28, WHITE, WIDTH // 2, 285, center=True)
        self.draw_button(self.btn_restart, "Рестарт", True)
        self.draw_button(self.btn_gameover_menu, "В меню", True)

    def draw_shop(self):
        """Экран магазина."""
        draw_grid(self.screen)
        draw_text(self.screen, "МАГАЗИН", 54, WHITE, WIDTH // 2, 60, center=True)
        draw_text(self.screen, f"Деньги: {self.player.money}$", 28, YELLOW,
                  WIDTH // 2, 110, center=True)
        draw_text(self.screen, "Прокачка игрока", 24, CYAN, 60, 140)
        draw_text(self.screen, "Оружие", 24, CYAN, 360, 140)

        for i, weapon in enumerate(self.player.weapons):
            draw_text(self.screen, weapon.name, 22, WHITE, 360 + i * 220, 175)

        for rect, key, label, cost in self.shop_buttons():
            enabled = cost == 0 or self.player.money >= cost
            self.draw_button(rect, label, enabled)

        draw_text(self.screen, "После магазина начнётся следующий уровень.",
                  20, GRAY, WIDTH // 2, HEIGHT - 25, center=True)

    def draw(self):
        """Рисует текущее состояние."""
        if self.state == "MENU":
            self.draw_menu()
        elif self.state == "PLAY":
            self.draw_play()
        elif self.state == "PAUSE":
            self.draw_play()
            self.draw_pause()
        elif self.state == "SHOP":
            self.draw_shop()
        elif self.state == "GAMEOVER":
            self.draw_play()
            self.draw_gameover()

    # ---------- ГЛАВНЫЙ ЦИКЛ ----------

    def run(self):
        """Главный цикл игры."""
        while self.running:
            dt = min(0.05, self.clock.tick(FPS) / 1000.0)
            self.handle_events()

            if self.state == "PLAY":
                self.update_play(dt)

            self.draw()
            pygame.display.flip()

        self.save_game()
        pygame.quit()


def main():
    """Точка входа."""
    game = Game()
    game.run()


if __name__ == "__main__":
    main()