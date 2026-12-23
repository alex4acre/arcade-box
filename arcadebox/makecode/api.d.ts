// The parts of MakeCode Arcade that Arcade Box can run. The converter checks
// every game against this list, and names anything a game uses that isn't here.
// The code behind each entry is in arcadebox/sdk/makecode.py.

interface Boolean { }
interface CallableFunction { }
interface Function { }
interface IArguments { }
interface NewableFunction { }
interface Number { toString(): string }
interface Object { }
interface RegExp { }
interface TemplateStringsArray { }
interface String {
    readonly length: number
    charAt(i: number): string
    charCodeAt(i: number): number
    indexOf(s: string): number
    includes(s: string): boolean
    substr(start: number, length?: number): string
    slice(start: number, end?: number): string
    split(separator: string): string[]
    toUpperCase(): string
    toLowerCase(): string
    trim(): string
    readonly [i: number]: string
}
interface Array<T> {
    length: number
    push(item: T): void
    pop(): T
    shift(): T
    unshift(item: T): void
    insertAt(i: number, item: T): void
    removeAt(i: number): T
    removeElement(item: T): boolean
    indexOf(item: T): number
    slice(start?: number, end?: number): T[]
    concat(other: T[]): T[]
    join(separator?: string): string
    reverse(): void
    sort(compare?: (a: T, b: T) => number): T[]
    filter(keep: (item: T, i: number) => boolean): T[]
    map<U>(change: (item: T, i: number) => U): U[]
    some(test: (item: T, i: number) => boolean): boolean
    every(test: (item: T, i: number) => boolean): boolean
    find(test: (item: T, i: number) => boolean): T
    forEach(use: (item: T, i: number) => void): void
    [i: number]: T
}
interface Buffer { readonly length: number }

declare function parseInt(s: string): number
declare function parseFloat(s: string): number
declare function randint(min: number, max: number): number
declare function pause(ms: number): void
declare function pauseUntil(condition: () => boolean, timeout?: number): void
declare function forever(body: () => void): void
declare function img(lits: any, ...args: any[]): Image
declare function hex(lits: any, ...args: any[]): Buffer
declare const screen: Image

declare namespace Math {
    const PI: number
    function abs(x: number): number
    function acos(x: number): number
    function asin(x: number): number
    function atan2(y: number, x: number): number
    function ceil(x: number): number
    function constrain(x: number, min: number, max: number): number
    function cos(x: number): number
    function exp(x: number): number
    function floor(x: number): number
    function idiv(a: number, b: number): number
    function log(x: number): number
    function max(a: number, b: number): number
    function min(a: number, b: number): number
    function percentChance(percent: number): boolean
    function pow(a: number, b: number): number
    function random(): number
    function randomRange(min: number, max: number): number
    function round(x: number): number
    function sign(x: number): number
    function sin(x: number): number
    function sqrt(x: number): number
    function tan(x: number): number
    function trunc(x: number): number
}

interface Image {
    readonly width: number
    readonly height: number
    clone(): Image
    copyFrom(from: Image): void
    doubled(): Image
    drawCircle(x: number, y: number, r: number, c: number): void
    drawImage(from: Image, x: number, y: number): void
    drawLine(x0: number, y0: number, x1: number, y1: number, c: number): void
    drawRect(x: number, y: number, w: number, h: number, c: number): void
    drawTransparentImage(from: Image, x: number, y: number): void
    fill(c: number): void
    fillCircle(x: number, y: number, r: number, c: number): void
    fillRect(x: number, y: number, w: number, h: number, c: number): void
    fillTriangle(x0: number, y0: number, x1: number, y1: number, x2: number, y2: number, c: number): void
    flipX(): void
    flipY(): void
    getPixel(x: number, y: number): number
    print(text: string, x: number, y: number, color?: number, font?: image.Font): void
    printCenter(text: string, y: number, color?: number, font?: image.Font): void
    replace(from: number, to: number): void
    setPixel(x: number, y: number, c: number): void
}
declare namespace image {
    interface Font { readonly charWidth: number; readonly charHeight: number }
    const font5: Font
    const font8: Font
    function create(w: number, h: number): Image
    function doubledFont(f: Font): Font
    function scaledFont(f: Font, size: number): Font
}

declare enum ControllerButtonEvent { Pressed, Released, Repeated }
declare enum ControllerButton { Left = 1, Up, Right, Down, A, B }
declare namespace controller {
    interface Button {
        isPressed(): boolean
        onEvent(event: ControllerButtonEvent, handler: () => void): void
    }
    interface Controller {
        A: Button
        B: Button
        up: Button
        down: Button
        left: Button
        right: Button
        menu: Button
        isPressed(button: ControllerButton): boolean
        onButtonEvent(button: ControllerButton, event: ControllerButtonEvent, handler: () => void): void
        moveSprite(s: Sprite, vx?: number, vy?: number): void
        dx(step?: number): number
        dy(step?: number): number
    }
    const player1: Controller
    const player2: Controller
    const player3: Controller
    const player4: Controller
    const A: Button
    const B: Button
    const up: Button
    const down: Button
    const left: Button
    const right: Button
    const menu: Button
    function moveSprite(s: Sprite, vx?: number, vy?: number): void
    function dx(step?: number): number
    function dy(step?: number): number
}

declare enum SpriteFlag { Ghost, RelativeToCamera, Invisible, AutoDestroy, StayInScreen, BounceOnWall, GhostThroughWalls }
interface Sprite {
    x: number
    y: number
    z: number
    vx: number
    vy: number
    ax: number
    ay: number
    left: number
    right: number
    top: number
    bottom: number
    lifespan: number
    scale: number
    rotationDegrees: number
    readonly width: number
    readonly height: number
    readonly image: Image
    destroy(): void
    kind(): number
    setKind(kind: number): void
    setFlag(flag: SpriteFlag, on: boolean): void
    setImage(img: Image): void
    setPosition(x: number, y: number): void
    setVelocity(vx: number, vy: number): void
    setStayInScreen(on: boolean): void
    setBounceOnWall(on: boolean): void
    overlapsWith(other: Sprite): boolean
    sayText(text: any, ms?: number, animated?: boolean, color?: number, box?: number): void
    say(text: any, ms?: number): void
    startEffect(effect: any, ms?: number): void
    tilemapLocation(): tiles.Location
}
declare namespace SpriteKind {
    const Player: number
    const Projectile: number
    const Food: number
    const Enemy: number
    function create(): number
}
declare namespace sprites {
    function create(img: Image, kind?: number): Sprite
    function createProjectileFromSprite(img: Image, from: Sprite, vx: number, vy: number): Sprite
    function createProjectileFromSide(img: Image, vx: number, vy: number): Sprite
    function allOfKind(kind: number): Sprite[]
    function destroy(s: Sprite): void
    function destroyAllSpritesOfKind(kind: number): void
    function onOverlap(a: number, b: number, handler: (a: Sprite, b: Sprite) => void): void
    function onCreated(kind: number, handler: (s: Sprite) => void): void
    function onDestroyed(kind: number, handler: (s: Sprite) => void): void
}

declare enum TileScale { Eight, Sixteen, ThirtyTwo }
declare namespace tiles {
    interface TileMapData { }
    interface Location { readonly column: number; readonly row: number; readonly x: number; readonly y: number }
    function createTilemap(data: Buffer, walls: Image, tiles: Image[], scale: TileScale): TileMapData
    function setCurrentTilemap(map: TileMapData): void
    function getTileLocation(column: number, row: number): Location
    function getTilesByType(tile: Image): Location[]
    function placeOnTile(s: Sprite, where: Location): void
    function placeOnRandomTile(s: Sprite, tile: Image): void
    function setTileAt(where: Location, tile: Image): void
    function setWallAt(where: Location, on: boolean): void
    function tileAtLocationEquals(where: Location, tile: Image): boolean
    function tileAtLocationIsWall(where: Location): boolean
}

declare namespace scene {
    interface Camera { }
    function cameraFollowSprite(s: Sprite): void
    function centerCameraAt(x: number, y: number): void
    function createRenderable(z: number, draw: (target: Image, camera: Camera) => void): void
    function onOverlapTile(kind: number, tile: Image, handler: (s: Sprite, where: tiles.Location) => void): void
    function setBackgroundColor(c: number): void
    function setBackgroundImage(img: Image): void
    function screenWidth(): number
    function screenHeight(): number
}

declare enum DialogLayout { Bottom, Top, Left, Right, Center, Full }
declare namespace game {
    function ask(title: any, subtitle?: any): boolean
    function gameOver(win: boolean): void
    function over(win?: boolean): void
    function onUpdate(update: () => void): void
    function onUpdateInterval(ms: number, update: () => void): void
    function reset(): void
    function runtime(): number
    function setGameOverMessage(win: boolean, message: string): void
    function setGameOverScoringType(type: any): void
    function showLongText(text: any, layout: DialogLayout): void
    function splash(title: any, subtitle?: any): void
}

declare namespace info {
    interface PlayerInfo {
        score(): number
        setScore(n: number): void
        changeScoreBy(n: number): void
        life(): number
        setLife(n: number): void
        changeLifeBy(n: number): void
        hasLife(): boolean
        onLifeZero(handler: () => void): void
    }
    const player1: PlayerInfo
    const player2: PlayerInfo
    const player3: PlayerInfo
    const player4: PlayerInfo
    function score(): number
    function setScore(n: number): void
    function changeScoreBy(n: number): void
    function showScore(on: boolean): void
    function highScore(): number
    function saveHighScore(): void
    function life(): number
    function setLife(n: number): void
    function changeLifeBy(n: number): void
    function showLife(on: boolean): void
    function onLifeZero(handler: () => void): void
    function startCountdown(seconds: number): void
    function stopCountdown(): void
    function onCountdownEnd(handler: () => void): void
}

declare namespace control {
    function runInParallel(body: () => void): void
    function inBackground(body: () => void): void
    function millis(): number
}

declare namespace settings {
    function exists(key: string): boolean
    function readNumber(key: string): number
    function readString(key: string): string
    function writeNumber(key: string, n: number): void
    function writeString(key: string, s: string): void
    function remove(key: string): void
    function clear(): void
}

declare enum WaveShape { Sine, Sawtooth, Triangle, Square, Noise }
declare enum SoundExpressionEffect { None, Vibrato, Tremolo, Warble }
declare enum InterpolationCurve { Linear, Curve, Logarithmic }
declare namespace music {
    interface Playable { }
    interface Melody { }
    enum PlaybackMode { UntilDone, InBackground, LoopingInBackground }
    const baDing: Melody
    const jumpUp: Melody
    const jumpDown: Melody
    const pewPew: Melody
    const powerUp: Melody
    const powerDown: Melody
    const thump: Melody
    const zapped: Melody
    const wawawawaa: Melody
    function createSoundEffect(wave: WaveShape, startFrequency: number, endFrequency: number, startVolume: number,
        endVolume: number, ms: number, effect: SoundExpressionEffect, curve: InterpolationCurve): Playable
    function melodyPlayable(m: Melody): Playable
    function play(sound: Playable, mode: PlaybackMode): void
    function setVolume(volume: number): void
    function stopAllSounds(): void
    function stringPlayable(notes: string, tempo: number): Playable
    function tonePlayable(frequency: number, ms: number): Playable
}
