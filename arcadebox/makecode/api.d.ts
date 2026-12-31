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
    reduce<U>(combine: (total: U, item: T, i: number) => U, start: U): U
    fill(value: T, start?: number, end?: number): T[]
    get(i: number): T
    set(i: number, value: T): void
    _pickRandom(): T
    [i: number]: T
}
interface Buffer {
    readonly length: number
    getUint8(at: number): number
    setUint8(at: number, value: number): void
    getNumber(format: NumberFormat, at: number): number
    setNumber(format: NumberFormat, at: number, value: number): void
    fill(value: number, start?: number, length?: number): void
    slice(start?: number, length?: number): Buffer
    concat(other: Buffer): Buffer
    write(at: number, other: Buffer): void
    equals(other: Buffer): boolean
    toHex(): string
    [i: number]: number
}
declare namespace Buffer {
    function create(size: number): Buffer
    function fromArray(bytes: number[]): Buffer
    function fromHex(text: string): Buffer
    function concat(buffers: Buffer[]): Buffer
}
declare enum NumberFormat {
    Int8LE = 1, UInt8LE, Int16LE, UInt16LE, Int32LE, Int8BE, UInt8BE, Int16BE, UInt16BE, Int32BE,
    UInt32LE, UInt32BE, Float32LE, Float64LE, Float32BE, Float64BE
}
declare namespace pins {
    function createBuffer(size: number): Buffer
    function createBufferFromArray(bytes: number[]): Buffer
}

declare function parseInt(s: string): number
declare function parseFloat(s: string): number
declare function randint(min: number, max: number): number
declare function pause(ms: number): void
declare function pauseUntil(condition: () => boolean, timeout?: number): void
declare function forever(body: () => void): void
declare function img(lits: any, ...args: any[]): Image
declare function hex(lits: any, ...args: any[]): Buffer
declare const screen: Image
declare namespace console { function log(...what: any[]): void }

// Pictures, tiles, maps, animations and songs from the asset editor
declare namespace assets {
    function image(lits: any, ...args: any[]): Image
    function tile(lits: any, ...args: any[]): Image
    function tilemap(lits: any, ...args: any[]): tiles.TileMapData
    function animation(lits: any, ...args: any[]): Image[]
    function song(lits: any, ...args: any[]): music.Playable
}
declare function tilemap(lits: any, ...args: any[]): tiles.TileMapData
declare function tilemap4(lits: any, ...args: any[]): tiles.TileMapData
declare function tilemap8(lits: any, ...args: any[]): tiles.TileMapData
declare function tilemap16(lits: any, ...args: any[]): tiles.TileMapData
declare function tilemap32(lits: any, ...args: any[]): tiles.TileMapData
declare namespace helpers {
    function _registerFactory(kind: string, find: (name: string) => any): void
    function registerTilemapFactory(find: (name: string) => any): void
    function stringTrim(s: string): string
}

declare namespace Math {
    const PI: number
    function abs(x: number): number
    function acos(x: number): number
    function asin(x: number): number
    function atan2(y: number, x: number): number
    function ceil(x: number): number
    function clamp(min: number, max: number, x: number): number
    function constrain(x: number, min: number, max: number): number
    function cos(x: number): number
    function exp(x: number): number
    function floor(x: number): number
    function idiv(a: number, b: number): number
    function log(x: number): number
    function max(a: number, b: number): number
    function min(a: number, b: number): number
    function percentChance(percent: number): boolean
    function pickRandom<T>(items: T[]): T
    function pow(a: number, b: number): number
    function random(): number
    function randomRange(min: number, max: number): number
    function round(x: number): number
    function roundWithPrecision(x: number, digits: number): number
    function sign(x: number): number
    function sin(x: number): number
    function sqrt(x: number): number
    function tan(x: number): number
    function trunc(x: number): number
}

interface Image {
    readonly width: number
    readonly height: number
    blit(xDst: number, yDst: number, wDst: number, hDst: number, src: Image, xSrc: number, ySrc: number, wSrc: number, hSrc: number,
        transparent: boolean, check: boolean): boolean
    clone(): Image
    copyFrom(from: Image): void
    doubled(): Image
    drawCircle(x: number, y: number, r: number, c: number): void
    drawImage(from: Image, x: number, y: number): void
    drawLine(x0: number, y0: number, x1: number, y1: number, c: number): void
    drawRect(x: number, y: number, w: number, h: number, c: number): void
    drawTransparentImage(from: Image, x: number, y: number): void
    equals(other: Image): boolean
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
    rotated(degrees: number): Image
    scroll(dx: number, dy: number): void
    setPixel(x: number, y: number, c: number): void
}
declare namespace image {
    interface Font { readonly charWidth: number; readonly charHeight: number }
    const font5: Font
    const font8: Font
    enum Dimension { Width, Height }
    function create(w: number, h: number): Image
    function getDimension(img: Image, dimension: Dimension): number
    function ofBuffer(data: Buffer): Image
    function setPalette(colors: Buffer): void
    function screenImage(): Image
    function doubledFont(f: Font): Font
    function scaledFont(f: Font, size: number): Font
}

declare enum ControllerButtonEvent { Pressed, Released, Repeated }
declare enum ControllerButton { Left = 1, Up, Right, Down, A, B }
declare namespace controller {
    interface Button {
        isPressed(): boolean
        onEvent(event: ControllerButtonEvent, handler: () => void): void
        addEventListener(event: ControllerButtonEvent, handler: () => void): void
        pauseUntil(event: ControllerButtonEvent): void
        repeatDelay: number
        repeatInterval: number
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
    const anyButton: Button
    function setRepeatDefault(delay: number, interval: number): void
    function moveSprite(s: Sprite, vx?: number, vy?: number): void
    function dx(step?: number): number
    function dy(step?: number): number
}

declare enum SpriteFlag { Ghost, RelativeToCamera, Invisible, AutoDestroy, StayInScreen, BounceOnWall, GhostThroughWalls,
    GhostThroughSprites, GhostThroughTiles, DestroyOnWall, ShowPhysics }
declare enum CollisionDirection { Left = 0, Top = 1, Right = 2, Bottom = 3 }
declare enum TileDirection { Left = 0, Top = 1, Right = 2, Bottom = 3, Center = 4 }
declare enum ScaleAnchor { Middle = 0, Top = 1, Left = 2, Right = 4, Bottom = 8, TopLeft = 3, TopRight = 5, BottomLeft = 10, BottomRight = 12 }
interface Sprite {
    x: number
    y: number
    z: number
    vx: number
    vy: number
    ax: number
    ay: number
    fx: number
    fy: number
    sx: number
    sy: number
    rotation: number
    readonly id: number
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
    destroy(effect?: effects.ParticleEffect, ms?: number): void
    onDestroyed(handler: () => void): void
    follow(target: Sprite, speed?: number, turnRate?: number): void
    unfollow(): void
    setScale(size: number, anchor?: ScaleAnchor): void
    changeScale(by: number, anchor?: ScaleAnchor): void
    isHittingTile(direction: CollisionDirection): boolean
    tileKindAt(direction: TileDirection, tile: Image): boolean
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
    startEffect(effect: effects.ParticleEffect, ms?: number): void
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
    function createProjectile(img: Image, vx: number, vy: number, kind?: number, from?: Sprite): Sprite
    function allOfKind(kind: number): Sprite[]
    function destroy(s: Sprite, effect?: effects.ParticleEffect, ms?: number): void
    function destroyAllSpritesOfKind(kind: number, effect?: effects.ParticleEffect, ms?: number): void
    function onOverlap(a: number, b: number, handler: (a: Sprite, b: Sprite) => void): void
    function onCreated(kind: number, handler: (s: Sprite) => void): void
    function onDestroyed(kind: number, handler: (s: Sprite) => void): void
}

declare namespace effects {
    interface ParticleEffect {
        start(at: Sprite, ms?: number, perSecond?: number): void
    }
    interface ScreenEffect extends ParticleEffect {
        startScreenEffect(ms?: number, perSecond?: number): void
        endScreenEffect(): void
    }
    interface ImageEffect {
        applyTo(s: Sprite): void
        startScreenEffect(times?: number, delay?: number): void
    }
    const spray: ParticleEffect, trail: ParticleEffect, fountain: ParticleEffect, rings: ParticleEffect
    const fire: ParticleEffect, warmRadial: ParticleEffect, coolRadial: ParticleEffect, halo: ParticleEffect
    const ashes: ParticleEffect, disintegrate: ParticleEffect
    const confetti: ScreenEffect, hearts: ScreenEffect, smiles: ScreenEffect, blizzard: ScreenEffect
    const bubbles: ScreenEffect, starField: ScreenEffect, clouds: ScreenEffect, none: ScreenEffect
    const dissolve: ImageEffect, melt: ImageEffect, slash: ImageEffect, splatter: ImageEffect
    function clearParticles(s: Sprite): void
}

declare namespace animation {
    interface PathPreset { }
    interface Animation {
        addAnimationFrame(frame: Image): void
        setInterval(ms: number): void
    }
    enum AnimationTypes { All, ImageAnimation, MovementAnimation }
    const flyToCenter: PathPreset, shake: PathPreset, bounceRight: PathPreset, bounceLeft: PathPreset
    const parachuteRight: PathPreset, parachuteLeft: PathPreset, easeRight: PathPreset, easeLeft: PathPreset
    const easeDown: PathPreset, easeUp: PathPreset, waveRight: PathPreset, waveLeft: PathPreset
    const bobbing: PathPreset, bobbingRight: PathPreset, bobbingLeft: PathPreset
    function runImageAnimation(s: Sprite, frames: Image[], ms?: number, loop?: boolean): void
    function runMovementAnimation(s: Sprite, path: string, ms?: number, loop?: boolean): void
    function stopAnimation(type: AnimationTypes, s: Sprite): void
    function animationPresets(path: PathPreset): string
    function createAnimation(action: number, ms: number): Animation
    function attachAnimation(s: Sprite, animation: Animation): void
    function setAction(s: Sprite, action: number): void
}

declare enum TileScale { Four, Eight, Sixteen, ThirtyTwo }
declare namespace tiles {
    interface TileMapData { readonly width: number; readonly height: number }
    interface Location {
        readonly column: number; readonly row: number; readonly col: number
        readonly x: number; readonly y: number; readonly tileSet: number
        readonly left: number; readonly right: number; readonly top: number; readonly bottom: number
        isWall(): boolean
        getImage(): Image
        getNeighboringLocation(direction: CollisionDirection): Location
        place(s: Sprite): void
    }
    type Tile = Location
    function createTilemap(data: Buffer, walls: Image, tiles: Image[], scale: TileScale): TileMapData
    function setCurrentTilemap(map: TileMapData): void
    function setTilemap(map: TileMapData): void
    function getTileLocation(column: number, row: number): Location
    function getTileAt(column: number, row: number): Image
    function getTileImage(where: Location): Image
    function tileImageAtLocation(where: Location): Image
    function getTilesByType(tile: Image): Location[]
    function getRandomTileByType(tile: Image): Location
    function placeOnTile(s: Sprite, where: Location): void
    function placeOnRandomTile(s: Sprite, tile: Image): void
    function setTileAt(where: Location, tile: Image): void
    function setWallAt(where: Location, on: boolean): void
    function tileAtLocationEquals(where: Location, tile: Image): boolean
    function tileAtLocationIsWall(where: Location): boolean
}

declare enum CameraProperty { X, Y, Left, Right, Top, Bottom }
declare namespace scene {
    interface Camera { }
    function backgroundColor(): number
    function backgroundImage(): Image
    function cameraLeft(): number
    function cameraTop(): number
    function cameraProperty(property: CameraProperty): number
    function cameraShake(size?: number, ms?: number): void
    function onHitWall(kind: number, handler: (s: Sprite, where: tiles.Location) => void): void
    function setTileMapLevel(map: tiles.TileMapData): void
    // maps in older games: a picture, where each color is a kind of tile
    function setTileMap(map: Image, scale?: TileScale): void
    function setTile(color: number, tile: Image, wall?: boolean): void
    function getTile(column: number, row: number): tiles.Location
    function getTilesByType(color: number): tiles.Location[]
    function setTileAt(where: tiles.Location, color: number): void
    function place(where: tiles.Location, s: Sprite): void
    function placeOnRandomTile(s: Sprite, color: number): void
    function onHitTile(kind: number, color: number, handler: (s: Sprite) => void): void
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
    function over(win?: boolean, effect?: any): void
    enum ScoringType { HighScore, LowScore, None }
    function onPaint(draw: () => void): void
    function onShade(draw: () => void): void
    function onUpdate(update: () => void): void
    function onUpdateInterval(ms: number, update: () => void): void
    function reset(): void
    function runtime(): number
    function setDialogCursor(picture: Image): void
    function setDialogFrame(picture: Image): void
    function setDialogTextColor(c: number): void
    function setGameOverEffect(win: boolean, effect: any): void
    function setGameOverPlayable(win: boolean, sound: music.Playable, loop?: boolean): void
    function waitAnyButton(): void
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
        onScore(score: number, handler: () => void): void
    }
    const player1: PlayerInfo
    const player2: PlayerInfo
    const player3: PlayerInfo
    const player4: PlayerInfo
    function score(): number
    function setScore(n: number): void
    function changeScoreBy(n: number): void
    function hasScore(): boolean
    function onScore(score: number, handler: () => void): void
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
    function changeCountdownBy(seconds: number): void
    function countdown(): number
    function showCountdown(on: boolean): void
    function onCountdownEnd(handler: () => void): void
}

declare namespace control {
    function runInParallel(body: () => void): void
    function inBackground(body: () => void): void
    function createBuffer(size: number): Buffer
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
declare enum SoundExpressionPlayMode { UntilDone, InBackground }
declare enum Sounds { PowerUp, PowerDown, JumpUp, JumpDown, BaDing, Wawawawaa, MagicWand, Siren }
declare enum BeatFraction { Whole = 1, Half = 2, Quarter = 4, Eighth = 8, Sixteenth = 16, Double = 32, Breve = 64, Triplet = 128 }
declare enum Note {
    C = 262, CSharp = 277, D = 294, Eb = 311, E = 330, F = 349, FSharp = 370, G = 392, GSharp = 415, A = 440, Bb = 466, B = 494,
    C3 = 131, CSharp3 = 139, D3 = 147, Eb3 = 156, E3 = 165, F3 = 175, FSharp3 = 185, G3 = 196, GSharp3 = 208, A3 = 220, Bb3 = 233, B3 = 247,
    C4 = 262, CSharp4 = 277, D4 = 294, Eb4 = 311, E4 = 330, F4 = 349, FSharp4 = 370, G4 = 392, GSharp4 = 415, A4 = 440, Bb4 = 466, B4 = 494,
    C5 = 523, CSharp5 = 555, D5 = 587, Eb5 = 622, E5 = 659, F5 = 698, FSharp5 = 740, G5 = 784, GSharp5 = 831, A5 = 880, Bb5 = 932, B5 = 988
}
declare namespace music {
    interface Playable { }
    class Melody {
        constructor(notes: string)
        play(volume?: number): void
        playUntilDone(volume?: number): void
        loop(volume?: number): void
        stop(): void
    }
    enum PlaybackMode { UntilDone, InBackground, LoopingInBackground }
    const baDing: Melody, wawawawaa: Melody, jumpUp: Melody, jumpDown: Melody, powerUp: Melody, powerDown: Melody
    const magicWand: Melody, siren: Melody, pewPew: Melody, knock: Melody, footstep: Melody, thump: Melody
    const smallCrash: Melody, bigCrash: Melody, zapped: Melody, buzzer: Melody, sonar: Melody, spooky: Melody, beamUp: Melody
    function createSoundEffect(wave: WaveShape, startFrequency: number, endFrequency: number, startVolume: number,
        endVolume: number, ms: number, effect: SoundExpressionEffect, curve: InterpolationCurve): Playable
    function createSong(data: Buffer): Playable
    function playSoundEffect(sound: Playable, mode: SoundExpressionPlayMode): void
    function playTone(frequency: number, ms: number): void
    function playMelody(notes: string, tempo: number): void
    function playSound(notes: string): void
    function playSoundUntilDone(notes: string): void
    function sounds(name: Sounds): string
    function ringTone(frequency: number): void
    function rest(ms: number): void
    function beat(fraction?: BeatFraction): number
    function tempo(): number
    function setTempo(tempo: number): void
    function changeTempoBy(change: number): void
    function volume(): number
    function melodyPlayable(m: Melody): Playable
    function play(sound: Playable, mode: PlaybackMode): void
    function setVolume(volume: number): void
    function stopAllSounds(): void
    function stringPlayable(notes: string, tempo: number): Playable
    function tonePlayable(frequency: number, ms: number): Playable
}
