// Converts a MakeCode Arcade game from TypeScript to Python.
//
//   node convert.js <typescript.js> <game folder> <output folder>
//
// Prints one line of JSON: {"files": [...]} or {"problems": [...]}.
// The Python runs on arcadebox/sdk/makecode.py. Files stay separate, but share
// one set of globals, as they do in MakeCode. Something in a namespace, such as
// Draw.tick, becomes a global with a longer name: Draw_tick.
"use strict"
const fs = require("fs")
const path = require("path")
const zlib = require("zlib")
const [, , tsPath, gameDir, outDir] = process.argv
const ts = require(path.resolve(tsPath))
const K = ts.SyntaxKind

const PY_WORDS = ("False None True and as assert async await break class continue def del elif else except finally for " +
    "from global if import in is lambda nonlocal not or pass raise return try while with yield").split(" ")
const PY_TAKEN = new Set([...PY_WORDS, ..."self len int abs min max any all str list range super property staticmethod next ord open".split(" ")])
const PY_WORD_SET = new Set(PY_WORDS)

// How tightly Python operators bind
const P = { TERNARY: 1, OR: 2, AND: 3, NOT: 4, COMPARE: 5, BITOR: 6, XOR: 7, BITAND: 8, SHIFT: 9, ADD: 10, MUL: 11, UNARY: 12, ATOM: 15 }

const problems = []
function lineOf(node) {
    const file = node.getSourceFile()
    return file.fileName.split("/").pop() + " line " + (file.getLineAndCharacterOfPosition(node.getStart()).line + 1)
}
function problem(node, text) {
    const message = `${text} (${lineOf(node)})`
    if (problems.indexOf(message) < 0) problems.push(message)
    return ["None", P.ATOM]
}
function finish(result) {
    process.stdout.write(JSON.stringify(result) + "\n")
    process.exit(0)
}

// ------------------------------------------------------------------ load
const config = JSON.parse(fs.readFileSync(path.join(gameDir, "pxt.json"), "utf8"))
// The version of something that comes with MakeCode is "*". Only extensions have a real one.
const extensions = Object.keys(config.dependencies || {}).filter(name => config.dependencies[name] != "*")
const names = (config.files || []).filter(f => /^[\w. -]+\.ts$/.test(f) && !f.endsWith(".d.ts"))
if (names.includes("main.ts")) names.push(...names.splice(names.indexOf("main.ts"), 1))    // MakeCode runs it last
if (!names.length) problems.push("no code files are listed in pxt.json")

const sources = new Map()
const GALLERY = "gallery.d.ts"
const API = ["api.d.ts", GALLERY]
for (const f of API) sources.set(f, fs.readFileSync(path.join(__dirname, f), "utf8"))
for (const f of names) sources.set(f, fs.readFileSync(path.join(gameDir, f), "utf8"))

// The asset editor keeps the pixels of tiles in .jres files: {"myTiles.tile1": base64}
const pictures = new Map()
for (const f of (config.files || []).filter(f => /^[\w. -]+\.jres$/.test(f))) {
    let entries
    try { entries = JSON.parse(fs.readFileSync(path.join(gameDir, f), "utf8")) } catch (e) { problems.push(`${f} is damaged`); continue }
    const shared = entries["*"] || {}
    for (const key of Object.keys(entries)) {
        const entry = typeof entries[key] == "string" ? { data: entries[key] } : entries[key]
        const space = (entry.namespace || shared.namespace || "").replace(/\.$/, "")
        if (key != "*" && typeof entry.data == "string") pictures.set((space ? space + "." : "") + (entry.id || key), entry.data)
    }
}
const options = { noLib: true, target: ts.ScriptTarget.ES5, preserveConstEnums: true, types: [], noResolve: true }
const host = {
    getSourceFile: (f, v) => sources.has(f) ? ts.createSourceFile(f, sources.get(f), v, true) : undefined,
    getDefaultLibFileName: () => "lib.d.ts", writeFile() { }, getCurrentDirectory: () => "",
    getCanonicalFileName: f => f, useCaseSensitiveFileNames: () => true, getNewLine: () => "\n",
    fileExists: f => sources.has(f), readFile: f => sources.get(f)
}
const program = ts.createProgram([...sources.keys()], options, host)
const checker = program.getTypeChecker()
const files = names.map(f => program.getSourceFile(f))

for (const file of files) {
    for (const d of program.getSyntacticDiagnostics(file)) {
        const line = file.getLineAndCharacterOfPosition(d.start).line + 1
        problems.push(`${ts.flattenDiagnosticMessageText(d.messageText, " ")} (${file.fileName} line ${line})`)
    }
    for (const d of program.getSemanticDiagnostics(file)) {
        // a name or a property that isn't in api.d.ts
        if ([2304, 2339, 2503, 2550, 2551, 2552, 2583, 2694].indexOf(d.code) < 0) continue
        const line = file.getLineAndCharacterOfPosition(d.start).line + 1
        let node = ts.getTokenAtPosition(file, d.start)
        if (node.parent && ts.isPropertyAccessExpression(node.parent) && (node.parent.name == node || d.code != 2339 && d.code != 2551))
            node = node.parent
        problems.push(`${node.getText().slice(0, 60)} (${file.fileName} line ${line})`)
    }
}
// Is everything the game asks for in the asset editor's files?
const assetTag = n => ts.isTaggedTemplateExpression(n) && /^(?:assets\.(\w+)|(tilemap)\d*)$/.exec(n.tag.getText())
const assetNames = new Map()
const look = (file, visit) => { const go = n => { visit(n); ts.forEachChild(n, go) }; go(file) }
for (const file of files) look(file, n => {
    const made = ts.isCallExpression(n) && /^helpers\.(_registerFactory|registerTilemapFactory)$/.exec(n.expression.getText())
    if (!made) return
    const kind = made[1] == "_registerFactory" && n.arguments[0] ? n.arguments[0].text : "tilemap"
    look(n, c => { if (ts.isCaseClause(c) && c.expression.text !== undefined) assetNames.set(kind + " " + c.expression.text.trim(), true) })
})
for (const file of files) look(file, n => {
    const tag = assetTag(n), name = tag && (n.template.text || "").trim()
    if (tag && !assetNames.has(`${tag[1] || tag[2]} ${name}`))
        problems.push(`the ${tag[1] || tag[2]} "${name}", missing from the project (${file.fileName} line ${file.getLineAndCharacterOfPosition(n.getStart()).line + 1})`)
})

// An extension only matters if the game uses something from it.
if (problems.length) finish({ problems: [...extensions.map(name => `the "${name}" extension`), ...problems] })

// ------------------------------------------------------------------ symbols
function symbolOf(node) {
    let s = checker.getSymbolAtLocation(node)
    if (s && s.flags & ts.SymbolFlags.Alias) s = checker.getAliasedSymbol(s)
    return s
}
function valueSymbol(id) {
    if (id.parent && ts.isShorthandPropertyAssignment(id.parent)) return checker.getShorthandAssignmentValueSymbol(id.parent)
    return symbolOf(id)
}
function declOf(s) { return s && (s.valueDeclaration || (s.declarations && s.declarations[0])) }
function isAmbient(s) { const d = declOf(s); return !d || API.indexOf(d.getSourceFile().fileName) >= 0 }
function isFunction(n) {
    return ts.isFunctionDeclaration(n) || ts.isFunctionExpression(n) || ts.isArrowFunction(n) || ts.isMethodDeclaration(n) ||
        ts.isConstructorDeclaration(n) || ts.isGetAccessor(n) || ts.isSetAccessor(n)
}
function enclosingFunction(n) {
    for (n = n.parent; n; n = n.parent) if (isFunction(n)) return n
    return null
}
function isLoop(n) {
    return ts.isForStatement(n) || ts.isForOfStatement(n) || ts.isWhileStatement(n) || ts.isDoStatement(n)
}
function walk(node, visit) { ts.forEachChild(node, c => { if (visit(c) !== false) walk(c, visit) }) }

// Every place a variable is changed after it is declared
const writes = new Map()
function noteWrite(target, node) {
    if (!ts.isIdentifier(target)) return
    const s = symbolOf(target)
    if (!writes.has(s)) writes.set(s, [])
    writes.get(s).push(node)
}
function isAssignment(n) {
    return ts.isBinaryExpression(n) && n.operatorToken.kind >= K.FirstAssignment && n.operatorToken.kind <= K.LastAssignment
}
function isStep(n) {
    return (ts.isPrefixUnaryExpression(n) || ts.isPostfixUnaryExpression(n)) &&
        (n.operator == K.PlusPlusToken || n.operator == K.MinusMinusToken)
}
for (const file of files) walk(file, n => {
    if (isAssignment(n)) noteWrite(n.left, n)
    else if (isStep(n)) noteWrite(n.operand, n)
})

// The scope a let or const lives in: a block, loop, case block or function
function blockOf(decl) {
    for (let n = decl.parent; n; n = n.parent)
        if (ts.isBlock(n) || isLoop(n) || ts.isCaseBlock(n) || ts.isModuleBlock(n) || ts.isSourceFile(n) || isFunction(n)) return n
}
function within(n, outer) { for (; n; n = n.parent) if (n == outer) return true; return false }
function isGlobalScope(block) { return ts.isSourceFile(block) || ts.isModuleBlock(block) }

function namespacePath(node) {
    const parts = []
    for (let n = node.parent; n; n = n.parent) if (ts.isModuleDeclaration(n)) parts.unshift(n.name.text)
    return parts
}

const pyNames = new Map()
function safe(name) { name = name.replace(/\$/g, "_"); return PY_TAKEN.has(name) ? name + "_" : name }
function safeProperty(name) { return PY_WORD_SET.has(name) ? name + "_" : name }

function nameOf(symbol) {
    if (pyNames.has(symbol)) return pyNames.get(symbol)
    const d = declOf(symbol)
    if (isAmbient(symbol)) return symbol.name
    const fn = enclosingFunction(d)
    if (fn && !ts.isParameter(d) || ts.isParameter(d)) {
        nameLocals(ts.isParameter(d) ? d.parent : fn)
        if (pyNames.has(symbol)) return pyNames.get(symbol)
    }
    let name = safe([...namespacePath(d), symbol.name].join("_"))
    // a variable inside a loop or block at the top of a file
    if (ts.isVariableDeclaration(d) && !isGlobalScope(blockOf(d))) name = "_" + name
    pyNames.set(symbol, name)
    return name
}

// Python has one set of names for a whole function, but TypeScript has one for
// each block. Rename a variable if it would clash with another in use there.
const named = new Set()
function nameLocals(fn) {
    if (named.has(fn)) return
    named.add(fn)
    const outerFn = enclosingFunction(fn)
    if (outerFn) nameLocals(outerFn)
    const locals = [], outside = new Set(), captured = new Set()
    const visit = n => {
        if ((ts.isParameter(n) || ts.isVariableDeclaration(n)) && ts.isIdentifier(n.name) || ts.isFunctionDeclaration(n)) {
            const owner = ts.isParameter(n) ? n.parent : enclosingFunction(n)
            if (owner == fn) locals.push(symbolOf(n.name))
        }
        if (ts.isIdentifier(n) && !(ts.isPropertyAccessExpression(n.parent) && n.parent.name == n)) {
            const s = valueSymbol(n), d = declOf(s)
            if (d && !within(d, fn)) outside.add(s)
            else if (d && enclosingFunction(n) != fn && within(enclosingFunction(n), fn)) captured.add(s)
        }
        // Draw.flakes inside a function reads the global Draw_flakes
        if (ts.isPropertyAccessExpression(n)) {
            const s = symbolOf(n.name), d = declOf(s)
            if (d && !within(d, fn) && (ts.isVariableDeclaration(d) || ts.isFunctionDeclaration(d))) outside.add(s)
        }
    }
    walk(fn, visit)
    const taken = new Set([...outside].map(nameOf))
    const used = []
    for (const s of new Set(locals)) {
        const block = ts.isParameter(declOf(s)) ? fn : blockOf(declOf(s))
        let base = safe(s.name), name = base
        for (let k = 2; taken.has(name) || used.some(u => u.name == name &&
            (captured.has(s) || captured.has(u.s) || within(u.block, block) || within(block, u.block))); k++) name = base + k
        used.push({ s, name, block })
        pyNames.set(s, name)
    }
}

// ------------------------------------------------------------------ types
function typeOf(node) { return checker.getTypeAtLocation(node) }
function isString(node) {
    const t = typeOf(node)
    return (t.isUnion() ? t.types : [t]).every(u => u.flags & ts.TypeFlags.StringLike)
}
function isArray(node) {
    const t = typeOf(node)
    return checker.isArrayType(t) || checker.isTupleType(t)
}
const INT_CALLS = ["Math.floor", "Math.round", "Math.ceil", "Math.idiv", "Math.trunc", "Math.randomRange", "randint"]
function calleeText(n) { return n.expression.getText() }

// Is this certain to be a whole number?
const checkingInt = new Set()
function isInt(n) {
    if (ts.isParenthesizedExpression(n)) return isInt(n.expression)
    if (ts.isNumericLiteral(n)) return Number.isInteger(Number(n.text)) && !/[.e]/i.test(n.getText().replace(/^0x.*/i, ""))
    if (ts.isPrefixUnaryExpression(n) && n.operator == K.MinusToken) return isInt(n.operand)
    if (ts.isPropertyAccessExpression(n) && n.name.text == "length") return true
    if (ts.isCallExpression(n)) return INT_CALLS.indexOf(calleeText(n)) >= 0
    if (ts.isConditionalExpression(n)) return isInt(n.whenTrue) && isInt(n.whenFalse)
    if (ts.isBinaryExpression(n)) {
        const op = n.operatorToken.kind
        if ([K.PlusToken, K.MinusToken, K.AsteriskToken].indexOf(op) >= 0) return isInt(n.left) && isInt(n.right)
        return [K.BarToken, K.AmpersandToken, K.CaretToken, K.LessThanLessThanToken, K.GreaterThanGreaterThanToken,
            K.GreaterThanGreaterThanGreaterThanToken].indexOf(op) >= 0
    }
    if (ts.isIdentifier(n) || ts.isPropertyAccessExpression(n)) {
        const s = symbolOf(ts.isIdentifier(n) ? n : n.name), d = declOf(s)
        if (!d) return false
        if (ts.isEnumMember(d)) return true
        if (!ts.isVariableDeclaration(d) || !d.initializer || isAmbient(s)) return false
        if (checkingInt.has(s)) return true
        checkingInt.add(s)
        const ok = isInt(d.initializer) && (writes.get(s) || []).every(w => isStep(w) ||
            isAssignment(w) && [K.EqualsToken, K.PlusEqualsToken, K.MinusEqualsToken, K.AsteriskEqualsToken]
                .indexOf(w.operatorToken.kind) >= 0 && isInt(w.right))
        checkingInt.delete(s)
        return ok
    }
    return false
}
// Is this certain not to be negative? Then Python's % matches TypeScript's.
function isPositive(n) {
    if (ts.isParenthesizedExpression(n)) return isPositive(n.expression)
    if (ts.isNumericLiteral(n)) return true
    if (ts.isPropertyAccessExpression(n) && n.name.text == "length") return true
    if (ts.isBinaryExpression(n)) {
        const op = n.operatorToken.kind
        if ([K.PlusToken, K.AsteriskToken, K.SlashToken, K.PercentToken].indexOf(op) >= 0) return isPositive(n.left) && isPositive(n.right)
        return false
    }
    if (ts.isIdentifier(n)) {
        const s = symbolOf(n), d = declOf(s)
        if (!d || !ts.isVariableDeclaration(d) || !d.initializer || !isPositive(d.initializer) || checkingInt.has(s)) return false
        return (writes.get(s) || []).every(w => isStep(w) ? w.operator == K.PlusPlusToken
            : w.operatorToken.kind == K.PlusEqualsToken && isPositive(w.right))
    }
    return false
}

// Is this certain not to be 0? Dividing by 0 is fine in TypeScript, but stops Python.
function isNonZero(n) {
    if (ts.isParenthesizedExpression(n)) return isNonZero(n.expression)
    if (ts.isNumericLiteral(n)) return Number(n.text) != 0
    if (ts.isPrefixUnaryExpression(n)) return n.operator == K.MinusToken && isNonZero(n.operand)
    if (ts.isPropertyAccessExpression(n) && n.getText() == "Math.PI") return true
    if (ts.isBinaryExpression(n) && n.operatorToken.kind == K.AsteriskToken) return isNonZero(n.left) && isNonZero(n.right)
    const s = ts.isIdentifier(n) ? symbolOf(n) : ts.isPropertyAccessExpression(n) ? symbolOf(n.name) : null, d = declOf(s)
    return !!d && ts.isVariableDeclaration(d) && !!d.initializer && !(writes.get(s) || []).length && isNonZero(d.initializer)
}
// Could this look for something past the end of a list, where TypeScript finds undefined?
function mayMiss(node) {
    if (!ts.isElementAccessExpression(node) || !isArray(node.expression)) return false
    const i = node.argumentExpression, d = ts.isIdentifier(i) && declOf(symbolOf(i))
    if (d && ts.isVariableDeclaration(d) && ts.isForStatement(d.parent.parent) && d.parent.parent.condition &&
        d.parent.parent.condition.getText().replace(/\s/g, "").startsWith(`${i.text}<${node.expression.getText()}.length`)) return false
    let p = node.parent
    while (ts.isParenthesizedExpression(p)) p = p.parent
    if (ts.isBinaryExpression(p)) return [K.EqualsEqualsToken, K.EqualsEqualsEqualsToken, K.ExclamationEqualsToken,
        K.ExclamationEqualsEqualsToken, K.AmpersandAmpersandToken, K.BarBarToken].indexOf(p.operatorToken.kind) >= 0
    return ts.isIfStatement(p) || ts.isConditionalExpression(p) && p.condition == node || ts.isVariableDeclaration(p) ||
        ts.isPrefixUnaryExpression(p) && p.operator == K.ExclamationToken
}

// ------------------------------------------------------------------ expressions
let out = []            // lines of the current file
let depth = 0
let functionCount = 0
function emit(line) { out.push(line ? "    ".repeat(depth) + line : "") }

const MATH = {
    abs: "abs", max: "max", min: "min", floor: "mc_floor", ceil: "mc_ceil", random: "mc_random", sin: "mc_sin", cos: "mc_cos",
    tan: "mc_tan", exp: "mc_exp", log: "mc_log", sqrt: "mc_sqrt", pow: "mc_pow", idiv: "mc_idiv", sign: "mc_sign",
    trunc: "int", atan2: "mc_atan2", acos: "mc_acos", asin: "mc_asin", constrain: "mc_constrain",
    randomRange: "randint", percentChance: "mc_percent_chance", clamp: "mc_clamp", pickRandom: "mc_pick",
    roundWithPrecision: "mc_round"
}
const BINARY = {
    [K.PlusToken]: ["+", P.ADD], [K.MinusToken]: ["-", P.ADD], [K.AsteriskToken]: ["*", P.MUL], [K.SlashToken]: ["/", P.MUL],
    [K.LessThanToken]: ["<", P.COMPARE], [K.LessThanEqualsToken]: ["<=", P.COMPARE], [K.GreaterThanToken]: [">", P.COMPARE],
    [K.GreaterThanEqualsToken]: [">=", P.COMPARE], [K.AmpersandToken]: ["&", P.BITAND], [K.BarToken]: ["|", P.BITOR],
    [K.CaretToken]: ["^", P.XOR]
}
const BITS = [K.AmpersandToken, K.BarToken, K.CaretToken]
const COMPOUND = {
    [K.PlusEqualsToken]: K.PlusToken, [K.MinusEqualsToken]: K.MinusToken, [K.AsteriskEqualsToken]: K.AsteriskToken,
    [K.SlashEqualsToken]: K.SlashToken, [K.PercentEqualsToken]: K.PercentToken, [K.AmpersandEqualsToken]: K.AmpersandToken,
    [K.BarEqualsToken]: K.BarToken, [K.CaretEqualsToken]: K.CaretToken, [K.LessThanLessThanEqualsToken]: K.LessThanLessThanToken,
    [K.GreaterThanGreaterThanEqualsToken]: K.GreaterThanGreaterThanToken,
    [K.GreaterThanGreaterThanGreaterThanEqualsToken]: K.GreaterThanGreaterThanGreaterThanToken
}

function at(node, min) {
    const [s, p] = expr(node)
    return p < min ? `(${s})` : s
}
function plain(node) { return expr(node)[0] }
function args(list) { return list.map(plain).join(", ") }
function pyString(s) {
    return '"' + s.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, "\\n").replace(/\r/g, "\\r").replace(/\t/g, "\\t")
        .replace(/[\0-\x1f]/g, c => "\\x" + c.charCodeAt(0).toString(16).padStart(2, "0")) + '"'
}
function asText(node) { return isString(node) ? at(node, P.ADD) : `mc_str(${plain(node)})` }
function isNull(n) { return n.kind == K.NullKeyword || ts.isIdentifier(n) && n.text == "undefined" }

// An empty list is true in TypeScript, but false in Python.
function condition(node) {
    if (ts.isParenthesizedExpression(node)) return condition(node.expression)
    if (ts.isPrefixUnaryExpression(node) && node.operator == K.ExclamationToken) {
        if (isArray(node.operand)) return [`${at(node.operand, P.BITOR)} is None`, P.COMPARE]
        const [s, p] = condition(node.operand)
        return [`not ${p < P.NOT ? `(${s})` : s}`, P.NOT]
    }
    if (ts.isBinaryExpression(node)) {
        const op = node.operatorToken.kind
        if (op == K.AmpersandAmpersandToken || op == K.BarBarToken) {
            const [word, prec] = op == K.BarBarToken ? ["or", P.OR] : ["and", P.AND]
            const side = n => { const [s, p] = condition(n); return p < prec ? `(${s})` : s }
            return [`${side(node.left)} ${word} ${side(node.right)}`, prec]
        }
    }
    if (isArray(node)) return [`${at(node, P.BITOR)} is not None`, P.COMPARE]
    return expr(node)
}

function binary(op, leftNode, rightNode, node) {
    if (op == K.PlusToken && (isString(leftNode) || isString(rightNode)))
        return [`${asText(leftNode)} + ${isString(rightNode) ? at(rightNode, P.MUL) : asText(rightNode)}`, P.ADD]
    if (op == K.PercentToken) {
        if (isPositive(leftNode) && isPositive(rightNode) && isNonZero(rightNode)) return [`${at(leftNode, P.MUL)} % ${at(rightNode, P.UNARY)}`, P.MUL]
        return [`mc_rem(${plain(leftNode)}, ${plain(rightNode)})`, P.ATOM]
    }
    if (op == K.SlashToken && !isNonZero(rightNode)) return [`mc_div(${plain(leftNode)}, ${plain(rightNode)})`, P.ATOM]
    const whole = n => isInt(n) ? at(n, P.ADD) : `int(${plain(n)})`
    if (op == K.GreaterThanGreaterThanToken) return [`${whole(leftNode)} >> ${whole(rightNode)}`, P.SHIFT]
    if (op == K.LessThanLessThanToken) return [`mc_shl(${plain(leftNode)}, ${plain(rightNode)})`, P.ATOM]
    if (op == K.GreaterThanGreaterThanGreaterThanToken) return [`mc_ushr(${plain(leftNode)}, ${plain(rightNode)})`, P.ATOM]
    if (op == K.BarToken && rightNode.getText() == "0") return [`mc_i32(${plain(leftNode)})`, P.ATOM]
    if (op == K.AsteriskAsteriskToken) return [`mc_pow(${plain(leftNode)}, ${plain(rightNode)})`, P.ATOM]
    if ([K.EqualsEqualsToken, K.EqualsEqualsEqualsToken, K.ExclamationEqualsToken, K.ExclamationEqualsEqualsToken].indexOf(op) >= 0) {
        const not = op == K.ExclamationEqualsToken || op == K.ExclamationEqualsEqualsToken
        const same = isNull(leftNode) || isNull(rightNode) || isArray(leftNode) || isArray(rightNode)
        const word = same ? (not ? "is not" : "is") : (not ? "!=" : "==")
        return [`${at(leftNode, P.BITOR)} ${word} ${at(rightNode, P.BITOR)}`, P.COMPARE]
    }
    if (op == K.AmpersandAmpersandToken) return [`${at(leftNode, P.AND)} and ${at(rightNode, P.AND)}`, P.AND]
    if (op == K.BarBarToken) return [`${at(leftNode, P.OR)} or ${at(rightNode, P.OR)}`, P.OR]
    const known = BINARY[op]
    if (!known) return problem(node, `"${node.getText().slice(0, 40)}"`)
    const [word, prec] = known
    if (BITS.indexOf(op) >= 0) {        // Python refuses these for 180.0, even though it's whole
        const side = (n, min) => isInt(n) ? at(n, min) : `int(${plain(n)})`
        return [`${side(leftNode, prec)} ${word} ${side(rightNode, prec + 1)}`, prec]
    }
    const compare = prec == P.COMPARE
    return [`${at(leftNode, compare ? prec + 1 : prec)} ${word} ${at(rightNode, prec + 1)}`, prec]
}

// seen["a"], for something that isn't a list: the names aren't known until the game runs
function isByName(node) {
    const t = typeOf(node.expression)
    if (isArray(node.expression) || isString(node.expression)) return false
    return isString(node.argumentExpression) || !!checker.getIndexInfoOfType(t, ts.IndexKind.String)
        || !(t.symbol && isAmbient(t.symbol))
}
function index(node) {
    if (isInt(node) || !/[/(]/.test(node.getText())) return plain(node)
    return `int(${plain(node)})`
}

// i++ inside a longer line, like list[i++]. The value is from before the step, or after it for ++i.
function stepInside(node, before) {
    let fn = node.parent
    while (fn && !ts.isFunctionLike(fn) && !ts.isPropertyDeclaration(fn)) fn = fn.parent
    if (fn && (ts.isPropertyDeclaration(fn) || ts.isArrowFunction(fn) && !ts.isBlock(fn.body)))
        return problem(node, `"${node.getText()}" inside a longer line`)
    let to = node.operand
    while (ts.isParenthesizedExpression(to)) to = to.expression
    const up = node.operator == K.PlusPlusToken, name = expr(to)[0]
    let text = `(${name} := ${name} ${up ? "+" : "-"} 1)`
    if (ts.isElementAccessExpression(to))
        text = `mc_step_at(${plain(to.expression)}, ${index(to.argumentExpression)}, ${up ? 1 : -1})`
    else if (name.includes(".")) {
        const dot = name.lastIndexOf(".")
        text = `mc_step(${name.slice(0, dot)}, "${name.slice(dot + 1)}", ${up ? 1 : -1})`
    }
    return before ? [`${text} ${up ? "-" : "+"} 1`, P.ADD] : [text, P.ATOM]
}
function hasStep(node) { return isStep(node) || !!ts.forEachChild(node, hasStep) }

function expr(node) {
    if (node.questionDotToken) return problem(node, `"${node.getText().slice(0, 40)}"`)
    switch (node.kind) {
        case K.ParenthesizedExpression: return expr(node.expression)
        case K.AsExpression: case K.TypeAssertionExpression: case K.NonNullExpression: return expr(node.expression)
        case K.NumericLiteral: return [node.getText(), P.ATOM]
        case K.StringLiteral: case K.NoSubstitutionTemplateLiteral: return [pyString(node.text), P.ATOM]
        case K.TrueKeyword: return ["True", P.ATOM]
        case K.FalseKeyword: return ["False", P.ATOM]
        case K.NullKeyword: return ["None", P.ATOM]
        case K.ThisKeyword: return ["self", P.ATOM]
        case K.Identifier: {
            if (node.text == "undefined") return ["None", P.ATOM]
            return [nameOf(valueSymbol(node)), P.ATOM]
        }
        case K.TemplateExpression: {
            const parts = node.head.text ? [pyString(node.head.text)] : []
            for (const span of node.templateSpans) {
                parts.push(asText(span.expression))
                if (span.literal.text) parts.push(pyString(span.literal.text))
            }
            return parts.length > 1 ? [parts.join(" + "), P.ADD] : [parts[0], P.ADD]
        }
        case K.TaggedTemplateExpression: {
            const tag = node.tag.getText()
            if (/^(assets\.\w+|tilemap\d*)$/.test(tag) && isAmbient(symbolOf(node.tag.name || node.tag)))
                return [`mc_asset("${tag.replace(/^assets\.|\d+$/g, "")}", ${pyString(node.template.text.trim())})`, P.ATOM]
            if (tag != "img" && tag != "hex") return problem(node, tag)
            const text = node.template.text
            return [`${tag}("""${text.replace(/[^0-9a-zA-Z.#\s]/g, "")}""")`, P.ATOM]
        }
        case K.ArrayLiteralExpression: return [`[${args(node.elements)}]`, P.ATOM]
        case K.SpreadElement: return [`*${at(node.expression, P.ATOM)}`, P.ATOM]
        case K.ObjectLiteralExpression: {
            // {"a": 1} has names that may not be words
            if (node.properties.some(p => p.name && ts.isStringLiteral(p.name) || p.name && ts.isNumericLiteral(p.name))
                && node.properties.every(p => ts.isPropertyAssignment(p) && !ts.isComputedPropertyName(p.name)))
                return [`mc_named({${node.properties.map(p => `${pyString(p.name.text)}: ${plain(p.initializer)}`).join(", ")}})`, P.ATOM]
            const parts = node.properties.map(p => {
                if (ts.isPropertyAssignment(p) && ts.isIdentifier(p.name)) return `${safeProperty(p.name.text)}=${plain(p.initializer)}`
                if (ts.isShorthandPropertyAssignment(p)) return `${safeProperty(p.name.text)}=${plain(p.name)}`
                problem(p, "this kind of object")
                return ""
            })
            return [`mc_object(${parts.join(", ")})`, P.ATOM]
        }
        case K.PrefixUnaryExpression: {
            if (node.operator == K.ExclamationToken) return condition(node)
            if (node.operator == K.MinusToken) return [`-${at(node.operand, P.UNARY)}`, P.UNARY]
            if (node.operator == K.PlusToken) return expr(node.operand)
            if (node.operator == K.TildeToken) return [`~${isInt(node.operand) ? at(node.operand, P.UNARY) : `int(${plain(node.operand)})`}`, P.UNARY]
            return stepInside(node, false)
        }
        case K.PostfixUnaryExpression: return stepInside(node, true)
        case K.BinaryExpression: {
            if (isAssignment(node)) return problem(node, `"${node.getText().slice(0, 40)}" inside a longer line`)
            return binary(node.operatorToken.kind, node.left, node.right, node)
        }
        case K.ConditionalExpression: {
            const [c, cp] = condition(node.condition)
            return [`${at(node.whenTrue, P.OR)} if ${cp < P.OR ? `(${c})` : c} else ${at(node.whenFalse, P.TERNARY)}`, P.TERNARY]
        }
        case K.ElementAccessExpression:
            if (isByName(node)) {
                const t = typeOf(node.expression)
                if (t.flags & ts.TypeFlags.Any || t.isClass()) return problem(node, `"${node.getText().slice(0, 40)}"`)
                return [`${at(node.expression, P.ATOM)}[${plain(node.argumentExpression)}]`, P.ATOM]
            }
            if (mayMiss(node)) return [`mc_get(${plain(node.expression)}, ${plain(node.argumentExpression)})`, P.ATOM]
            return [`${at(node.expression, P.ATOM)}[${index(node.argumentExpression)}]`, P.ATOM]
        case K.PropertyAccessExpression: return property(node)
        case K.CallExpression: return call(node)
        case K.NewExpression: return [`${at(node.expression, P.ATOM)}(${args(node.arguments || [])})`, P.ATOM]
        case K.ArrowFunction: case K.FunctionExpression: return functionValue(node)
    }
    return problem(node, `"${node.getText().slice(0, 40)}"`)
}

// A picture or song from MakeCode's gallery. Only the ones a game uses go into it.
let gallery = null
const fromGallery = new Map()
function galleryPicture(name) {
    if (!gallery) gallery = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, "gallery.json.gz"))))
    const short = name.replace(/\./g, "_")
    fromGallery.set(short, `${short} = ${stored(gallery[name], name.startsWith("sprites.songs."))}`)
    return short
}
function stored(data, isSong) {
    data = data.replace(/[^A-Za-z0-9+/=]/g, "")
    return isSong ? `music.createSong(mc_bytes("${data}"))` : `image.ofBuffer(mc_bytes("${data}"))`
}

function property(node) {
    if (typeOf(node.expression).flags & ts.TypeFlags.Any && node.expression.kind != K.SuperKeyword)
        return problem(node, `"${node.getText().slice(0, 40)}", because its type isn't clear`)
    const s = symbolOf(node.name), d = declOf(s)
    if (d && d.getSourceFile().fileName == GALLERY) return [galleryPicture([...namespacePath(d), s.name].join(".")), P.ATOM]
    if (node.name.text == "length" && (isArray(node.expression) || isString(node.expression))) return [`len(${plain(node.expression)})`, P.ATOM]
    if (d && !isAmbient(s)) {
        if (ts.isEnumMember(d)) return [`${nameOf(symbolOf(d.parent.name))}_${node.name.text}`, P.ATOM]
        // a member of a namespace in the game
        const inNamespace = (ts.isVariableDeclaration(d) || ts.isFunctionDeclaration(d) || ts.isClassDeclaration(d))
        if (inNamespace) return [nameOf(s), P.ATOM]
    }
    if (node.expression.getText() == "Math") return node.name.text == "PI" ? ["mc_pi", P.ATOM] : problem(node, node.getText())
    const base = node.expression.kind == K.SuperKeyword ? "super()" : at(node.expression, P.ATOM)
    return [`${base}.${safeProperty(node.name.text)}`, P.ATOM]
}

// Runs `make` with a callback's code for one item: [variable name, code]
function withItem(fn, make) {
    if (ts.isArrowFunction(fn) && !ts.isBlock(fn.body) && fn.parameters.length == 1 && !isAssignment(fn.body) && !isStep(fn.body)) {
        nameLocals(fn)
        return make(nameOf(symbolOf(fn.parameters[0].name)), fn.body)
    }
    return null
}

function call(node) {
    const fn = node.expression, a = node.arguments
    if (fn.kind == K.SuperKeyword) return [`super().__init__(${args(a)})`, P.ATOM]
    if (ts.isIdentifier(fn) && isAmbient(symbolOf(fn))) {
        if (fn.text == "parseInt" || fn.text == "parseFloat") return [`mc_${fn.text}(${args(a)})`, P.ATOM]
    }
    if (ts.isPropertyAccessExpression(fn)) {
        const name = fn.name.text
        if (fn.expression.getText() == "Math" && isAmbient(symbolOf(fn.name))) {
            if (name == "round") return [`mc_floor(${at(a[0], P.ADD)} + 0.5)`, P.ATOM]
            return [`${MATH[name]}(${args(a)})`, P.ATOM]
        }
        if (isArray(fn.expression)) return arrayCall(node, fn, name, a)
        if (isString(fn.expression)) return stringCall(node, fn, name, a)
        if (name == "toString") return [`mc_str(${plain(fn.expression)})`, P.ATOM]
    }
    return [`${at(fn, P.ATOM)}(${args(a)})`, P.ATOM]
}

function arrayCall(node, fn, name, a) {
    const list = at(fn.expression, P.ATOM)
    const each = (f, make) => withItem(f, make) || make("mc_item", null)
    const counts = f => { const sig = checker.getSignaturesOfType(typeOf(f), ts.SignatureKind.Call)[0]; return sig && sig.parameters.length > 1 }
    const counted = a[0] && /^(filter|map|some|every|find)$/.test(name) && counts(a[0])
    const items = counted ? `enumerate(${list})` : list
    const one = v => counted ? `mc_i, ${v}` : v
    const test = (f, body) => body ? condition(body)[0] : `${at(f, P.ATOM)}(mc_item${counted ? ", mc_i" : ""})`
    // "x if a else b" needs brackets after the "if" of a list
    const only = (f, body) => { const [text, level] = body ? condition(body) : [test(f), P.ATOM]; return level < P.OR ? `(${text})` : text }
    switch (name) {
        case "push": return [`${list}.append(${args(a)})`, P.ATOM]
        case "pop": return [`${list}.pop()`, P.ATOM]
        case "shift": return [`${list}.pop(0)`, P.ATOM]
        case "removeAt": return [`${list}.pop(${plain(a[0])})`, P.ATOM]
        case "unshift": return [`${list}.insert(0, ${args(a)})`, P.ATOM]
        case "insertAt": return [`${list}.insert(${args(a)})`, P.ATOM]
        case "removeElement": return [`mc_remove(${list}, ${args(a)})`, P.ATOM]
        case "indexOf": return [`mc_index(${list}, ${args(a)})`, P.ATOM]
        case "slice": return [`${list}[${a[0] ? plain(a[0]) : ""}:${a[1] ? plain(a[1]) : ""}]`, P.ATOM]
        case "concat": return [`${list} + ${at(a[0], P.MUL)}`, P.ADD]
        case "join": return [`mc_join(${list}, ${a[0] ? plain(a[0]) : '","'})`, P.ATOM]
        case "reverse": return [`${list}.reverse()`, P.ATOM]
        case "sort":
            if (!ts.isExpressionStatement(node.parent)) return problem(node, '"sort" inside a longer line')
            return [a[0] ? `${list}.sort(key=mc_compare(${plain(a[0])}))` : `${list}.sort()`, P.ATOM]
        case "filter": return each(a[0], (v, b) => [`[${v} for ${one(v)} in ${items} if ${only(a[0], b)}]`, P.ATOM])
        case "map": return each(a[0], (v, b) => [`[${b ? plain(b) : test(a[0])} for ${one(v)} in ${items}]`, P.ATOM])
        case "some": return each(a[0], (v, b) => [`any(${test(a[0], b)} for ${one(v)} in ${items})`, P.ATOM])
        case "every": return each(a[0], (v, b) => [`all(${test(a[0], b)} for ${one(v)} in ${items})`, P.ATOM])
        case "find": return each(a[0], (v, b) => [`next((${v} for ${one(v)} in ${items} if ${only(a[0], b)}), None)`, P.ATOM])
        case "forEach": return [`mc_each(${list}, ${plain(a[0])}${counts(a[0]) ? ", True" : ""})`, P.ATOM]
        case "reduce": return [`mc_reduce(${list}, ${plain(a[0])}, ${plain(a[1])}${checker.getSignaturesOfType(typeOf(a[0]), ts.SignatureKind.Call)[0].parameters.length > 2 ? ", True" : ""})`, P.ATOM]
        case "fill": return [`mc_fill(${list}, ${args(a)})`, P.ATOM]
        case "get": return [`mc_get(${list}, ${args(a)})`, P.ATOM]
        case "set": return [`mc_set(${list}, ${args(a)})`, P.ATOM]
        case "_pickRandom": return [`mc_pick(${list})`, P.ATOM]
    }
    return problem(node, `"${name}" on a list`)
}

function stringCall(node, fn, name, a) {
    const s = at(fn.expression, P.ATOM)
    switch (name) {
        case "charAt": return [`mc_char(${s}, ${plain(a[0])})`, P.ATOM]
        case "charCodeAt": return [`ord(${s}[${index(a[0])}])`, P.ATOM]
        case "indexOf": return [`${s}.find(${args(a)})`, P.ATOM]
        case "includes": return [`${at(a[0], P.BITOR)} in ${s}`, P.COMPARE]
        case "substr": return [`mc_substr(${s}, ${args(a)})`, P.ATOM]
        case "slice": return [`${s}[${plain(a[0])}:${a[1] ? plain(a[1]) : ""}]`, P.ATOM]
        case "split": return [a[0].text === "" ? `list(${s})` : `${s}.split(${args(a)})`, P.ATOM]
        case "toUpperCase": return [`${s}.upper()`, P.ATOM]
        case "toLowerCase": return [`${s}.lower()`, P.ATOM]
        case "trim": return [`${s}.strip()`, P.ATOM]
        case "toString": return [s, P.ATOM]
    }
    return problem(node, `"${name}" on text`)
}

// ------------------------------------------------------------------ functions
// A callback in a loop has to remember this turn's variables.
function loopVariables(fn) {
    const found = new Set()
    walk(fn, n => {
        if (!ts.isIdentifier(n) || ts.isPropertyAccessExpression(n.parent) && n.parent.name == n) return
        const s = valueSymbol(n), d = declOf(s)
        if (!d || !ts.isVariableDeclaration(d) || within(d, fn)) return
        let loop = fn.parent
        while (loop && !isFunction(loop) && !(isLoop(loop) && within(d, loop))) loop = loop.parent
        if (!loop || isFunction(loop)) return
        const header = ts.isForStatement(loop) && loop.initializer && within(d, loop.initializer)
        if (header || !(writes.get(s) || []).length) found.add(nameOf(s))
    })
    return [...found]
}

function parameters(fn, first) {
    nameLocals(fn)
    const list = first ? [first] : []
    for (const p of fn.parameters) {
        if (!ts.isIdentifier(p.name) || p.dotDotDotToken) { problem(p, "this kind of parameter"); continue }
        const name = nameOf(symbolOf(p.name))
        list.push(p.initializer ? `${name}=${plain(p.initializer)}` : p.questionToken ? `${name}=None` : name)
    }
    if (ts.isArrowFunction(fn) || ts.isFunctionExpression(fn)) {
        // MakeCode lets a callback leave out the parameters it doesn't use
        const type = checker.getContextualType(fn)
        const sig = type && checker.getSignaturesOfType(type, ts.SignatureKind.Call)[0]
        for (let i = fn.parameters.length; sig && i < sig.parameters.length; i++) list.push(`_${i + 1}=None`)
        for (const v of loopVariables(fn)) list.push(`${v}=${v}`)
    }
    return list.join(", ")
}

function functionValue(fn, name) {
    if (!name && !ts.isBlock(fn.body) && !isAssignment(fn.body) && !isStep(fn.body)) {
        const p = parameters(fn)
        const isVoid = typeOf(fn.body).flags & ts.TypeFlags.Void
        return [`lambda${p ? " " + p : ""}: ${isVoid ? plain(fn.body) : at(fn.body, P.TERNARY)}`, 0]
    }
    if (!name) {
        // Python needs a name for a function with more than one line
        for (let n = fn.parent; n && !ts.isStatement(n); n = n.parent)
            if (ts.isArrowFunction(n)) return problem(fn, "a function inside a one-line function")
        name = `_function${++functionCount}`
    }
    emitFunction(fn, name)
    return [name, P.ATOM]
}

function emitFunction(fn, name, first, before, statements) {
    emit(`def ${name}(${parameters(fn, first)}):`)
    depth++
    const start = out.length
    // which outer variables does it change?
    const globals = new Set(), outers = new Set()
    walk(fn.body, n => {
        if (isFunction(n)) return false
        const target = isAssignment(n) ? n.left : isStep(n) ? n.operand : null
        if (!target) return
        if (!ts.isIdentifier(target) && !ts.isPropertyAccessExpression(target)) return
        const s = symbolOf(ts.isIdentifier(target) ? target : target.name), d = declOf(s)
        if (!d || !ts.isVariableDeclaration(d) && !ts.isParameter(d) || within(d, fn)) return
        if (ts.isParameter(d) && ts.isPropertyAccessExpression(target)) return
        if (ts.isParameter(d) || enclosingFunction(d)) outers.add(nameOf(s))
        else globals.add(nameOf(s))
    })
    if (globals.size) emit(`global ${[...globals].join(", ")}`)
    if (outers.size) emit(`nonlocal ${[...outers].join(", ")}`)
    if (before) before()
    if (ts.isBlock(fn.body)) block(statements || fn.body.statements)
    else if (isAssignment(fn.body) || isStep(fn.body)) change(fn.body)
    else emit(`return ${plain(fn.body)}`)
    if (out.slice(start).every(l => !l.trim() || l.trim()[0] == "#")) emit("pass")
    depth--
}

// ------------------------------------------------------------------ statements
function comments(node) {
    const text = node.getSourceFile().text
    let end = node.pos
    const gap = to => { if (end && /\n\s*\n/.test(text.slice(end, to))) emit("") }
    for (const r of ts.getLeadingCommentRanges(text, node.pos) || []) {
        gap(r.pos)
        comment(text.slice(r.pos, r.end))
        end = r.end
    }
    gap(node.getStart())
}
function comment(text) {
    if (text.startsWith("//")) emit("#" + text.slice(2).trimEnd())
    else for (const l of text.slice(2, -2).split("\n")) {
        const t = l.trim().replace(/^\*+ ?/, "")
        if (t) emit("# " + t)
    }
}
function sideComment(node, start) {
    const text = node.getSourceFile().text
    const r = (ts.getTrailingCommentRanges(text, node.end) || [])[0]
    if (!r || out.length <= start || !text.slice(r.pos, r.end).startsWith("//")) return
    if (out.length == start + 1) out[start] += "  #" + text.slice(r.pos + 2, r.end).trimEnd()
}

function block(statements) {
    // A function can be used above the place where it is written.
    for (const s of statements) if (ts.isFunctionDeclaration(s)) statement(s)
    for (const s of statements) if (!ts.isFunctionDeclaration(s)) statement(s)
}
function body(node) {
    depth++
    const start = out.length
    if (ts.isBlock(node)) block(node.statements)
    else statement(node)
    if (out.slice(start).every(l => !l.trim() || l.trim()[0] == "#")) emit("pass")
    depth--
}

function target(node) {
    const [s] = expr(node)
    return s
}

function change(node) {     // an assignment, ++ or --
    if (isStep(node)) {
        emit(`${target(node.operand)} ${node.operator == K.PlusPlusToken ? "+=" : "-="} 1`)
        return
    }
    const op = node.operatorToken.kind
    if (op == K.EqualsToken) {
        // a list grows if something is put past its end
        if (ts.isElementAccessExpression(node.left) && isArray(node.left.expression) && !isAssignment(node.right)) {
            const isCallback = ts.isArrowFunction(node.right) || ts.isFunctionExpression(node.right)
            emit(`mc_set(${plain(node.left.expression)}, ${plain(node.left.argumentExpression)}, ${isCallback ? functionValue(node.right)[0] : plain(node.right)})`)
            return
        }
        if (ts.isPropertyAccessExpression(node.left) && node.left.name.text == "length") {
            emit(`del ${at(node.left.expression, P.ATOM)}[${plain(node.right)}:]`)
            return
        }
        if (isAssignment(node.right)) {     // a = b = 1
            change(node.right)
            emit(`${target(node.left)} = ${plain(node.right.left)}`)
            return
        }
        const isCallback = ts.isArrowFunction(node.right) || ts.isFunctionExpression(node.right)
        emit(`${target(node.left)} = ${isCallback ? functionValue(node.right)[0] : plain(node.right)}`)
        return
    }
    const plainOp = COMPOUND[op]
    if (hasStep(node.left)) { problem(node, `"${node.getText().slice(0, 40)}"`); return }   // it could step twice
    if (!plainOp) { problem(node, `"${node.getText().slice(0, 40)}"`); return }
    if (plainOp == K.PlusToken && isString(node.left)) emit(`${target(node.left)} += ${isString(node.right) ? plain(node.right) : asText(node.right)}`)
    else if (BINARY[plainOp] && !(BITS.indexOf(plainOp) >= 0 && !(isInt(node.left) && isInt(node.right))) && !(plainOp == K.SlashToken && !isNonZero(node.right))) emit(`${target(node.left)} ${BINARY[plainOp][0]}= ${plain(node.right)}`)
    else emit(`${target(node.left)} = ${binary(plainOp, node.left, node.right, node)[0]}`)
}

function variable(d) {
    if (!ts.isIdentifier(d.name)) { problem(d, "this kind of variable"); return }
    const name = nameOf(symbolOf(d.name))
    const kept = d.initializer && /^(image\.ofBuffer|music\.createSong)\(hex`\s*`\)$/.exec(d.initializer.getText())
    if (kept) {     // the pixels are in a .jres file
        const id = [...namespacePath(d), d.name.text].join(".")
        if (pictures.has(id)) emit(`${name} = ${stored(pictures.get(id), kept[1] == "music.createSong")}`)
        else problem(d, `${id}, a picture missing from the project`)
        return
    }
    if (d.initializer && (ts.isArrowFunction(d.initializer) || ts.isFunctionExpression(d.initializer))) functionValue(d.initializer, name)
    else emit(`${name} = ${d.initializer ? plain(d.initializer) : "None"}`)
}

const loops = []        // what "continue" has to do first, for each loop we are in
function statement(node) {
    comments(node)
    const start = out.length
    switch (node.kind) {
        case K.EmptyStatement: case K.InterfaceDeclaration: case K.TypeAliasDeclaration: break
        case K.Block: block(node.statements); break
        case K.VariableStatement: node.declarationList.declarations.forEach(variable); break
        case K.ExpressionStatement: {
            let e = node.expression
            while (ts.isParenthesizedExpression(e)) e = e.expression
            if (isAssignment(e) || isStep(e)) change(e)
            else emitExpression(e)
            break
        }
        case K.FunctionDeclaration: if (node.body) emitFunction(node, nameOf(symbolOf(node.name))); break
        case K.ReturnStatement: emit(node.expression ? `return ${plain(node.expression)}` : "return"); break
        case K.IfStatement: ifStatement(node, "if"); break
        case K.WhileStatement:
            emit(`while ${condition(node.expression)[0]}:`)
            loops.push(null); body(node.statement); loops.pop()
            break
        case K.DoStatement:
            emit("while True:")
            loops.push(() => { emit(`if not (${condition(node.expression)[0]}):`); depth++; emit("break"); depth-- })
            body(node.statement)
            depth++; loops.pop()(); depth--
            break
        case K.ForStatement: forStatement(node); break
        case K.ForOfStatement: {
            const d = ts.isVariableDeclarationList(node.initializer) ? node.initializer.declarations[0] : null
            if (!d || !ts.isIdentifier(d.name)) { problem(node, "this kind of loop"); break }
            emit(`for ${nameOf(symbolOf(d.name))} in ${plain(node.expression)}:`)
            loops.push(null); body(node.statement); loops.pop()
            break
        }
        case K.BreakStatement: emit("break"); break
        case K.ContinueStatement: {
            const step = loops[loops.length - 1]
            if (step) step()
            emit("continue")
            break
        }
        case K.SwitchStatement: switchStatement(node); break
        case K.ClassDeclaration: classDeclaration(node); break
        case K.EnumDeclaration: enumDeclaration(node); break
        case K.ModuleDeclaration: moduleItems([node]).forEach(emitItem); break
        default: problem(node, `"${node.getText().split("\n")[0].slice(0, 40)}"`)
    }
    sideComment(node, start)
}
function emitExpression(e) {
    if (ts.isConditionalExpression(e) || ts.isBinaryExpression(e) && e.operatorToken.kind == K.AmpersandAmpersandToken) {
        const and = ts.isBinaryExpression(e)        // ready && start()
        emit(`if ${condition(and ? e.left : e.condition)[0]}:`)
        depth++; emitExpression(and ? e.right : e.whenTrue); depth--
        if (!and) { emit("else:"); depth++; emitExpression(e.whenFalse); depth-- }
    } else emit(plain(e))
}

function ifStatement(node, word) {
    emit(`${word} ${condition(node.expression)[0]}:`)
    body(node.thenStatement)
    const other = node.elseStatement
    if (!other) return
    if (ts.isIfStatement(other)) {
        // a function written inside the condition has to come before the whole if
        let hasFunction = false
        walk(other.expression, n => { if ((ts.isArrowFunction(n) || ts.isFunctionExpression(n)) && ts.isBlock(n.body)) hasFunction = true })
        if (!hasFunction) { ifStatement(other, "elif"); return }
    }
    emit("else:")
    body(other)
}

function forStatement(node) {
    const list = node.initializer && ts.isVariableDeclarationList(node.initializer) ? node.initializer.declarations : []
    const c = node.condition, step = node.incrementor
    if (list.length == 1 && list[0].initializer && c && ts.isBinaryExpression(c) && step) {
        const s = symbolOf(list[0].name)
        const by = isStep(step) ? (step.operator == K.PlusPlusToken ? "1" : "-1")
            : isAssignment(step) && step.operatorToken.kind == K.PlusEqualsToken && ts.isNumericLiteral(step.right) ? step.right.getText()
                : isAssignment(step) && step.operatorToken.kind == K.MinusEqualsToken && ts.isNumericLiteral(step.right) ? "-" + step.right.getText() : null
        const up = by && by[0] != "-"
        const op = c.operatorToken.kind
        const fits = up ? op == K.LessThanToken || op == K.LessThanEqualsToken : op == K.GreaterThanToken || op == K.GreaterThanEqualsToken
        const onlyHere = (writes.get(s) || []).every(w => w == step)
        if (by && fits && onlyHere && ts.isIdentifier(c.left) && symbolOf(c.left) == s && steady(c.right, node.statement)) {
            const first = plain(list[0].initializer)
            const inclusive = op == K.LessThanEqualsToken || op == K.GreaterThanEqualsToken
            const whole = isInt(list[0].initializer) && isInt(c.right) && Number.isInteger(Number(by))
            let last = plain(c.right)
            if (whole && inclusive) last = `${at(c.right, P.ADD)} ${up ? "+" : "-"} 1`
            const parts = by == "1" ? (first == "0" ? [last] : [first, last]) : [first, last, by]
            const range = whole ? `range(${parts.join(", ")})` : `mc_range(${first}, ${last}, ${by}${inclusive ? ", True" : ""})`
            emit(`for ${nameOf(s)} in ${range}:`)
            loops.push(null); body(node.statement); loops.pop()
            return
        }
    }
    if (list.length) list.forEach(variable)
    else if (node.initializer) steps(node.initializer)
    emit(`while ${c ? condition(c)[0] : "True"}:`)
    const next = step ? () => steps(step) : null
    loops.push(next); body(node.statement); loops.pop()
    if (next) { depth++; next(); depth-- }
}
function steps(e) {
    if (ts.isBinaryExpression(e) && e.operatorToken.kind == K.CommaToken) { steps(e.left); steps(e.right) }
    else if (isAssignment(e) || isStep(e)) change(e)
    else emit(plain(e))
}
// Will this stay the same for the whole loop?
function steady(bound, loopBody) {
    let ok = true
    const roots = new Set(), texts = new Set()
    const look = n => {
        if (ts.isCallExpression(n) && INT_CALLS.indexOf(calleeText(n)) < 0 && !/^Math\./.test(calleeText(n))) ok = false
        if (ts.isIdentifier(n) && !(ts.isPropertyAccessExpression(n.parent) && n.parent.name == n)) roots.add(symbolOf(n))
        if (ts.isPropertyAccessExpression(n)) { texts.add(n.getText()); roots.add(symbolOf(n.name)) }
    }
    look(bound); walk(bound, look)
    for (const s of roots) if ((writes.get(s) || []).some(w => within(w, loopBody))) ok = false
    walk(loopBody, n => {
        if (isAssignment(n) && ts.isPropertyAccessExpression(n.left) && roots.has(symbolOf(n.left.name))) ok = false
        if (isStep(n) && ts.isPropertyAccessExpression(n.operand) && roots.has(symbolOf(n.operand.name))) ok = false
        if (ts.isCallExpression(n) && ts.isPropertyAccessExpression(n.expression) && isArray(n.expression.expression) &&
            /^(push|pop|shift|unshift|insertAt|removeAt|removeElement)$/.test(n.expression.name.text) &&
            texts.has(n.expression.expression.getText() + ".length")) ok = false
    })
    return ok
}

function switchStatement(node) {
    const value = `_switch${++functionCount}`
    emit(`${value} = ${plain(node.expression)}`)
    let word = "if", tests = [], hasDefault = false
    const clauses = node.caseBlock.clauses
    clauses.forEach((clause, i) => {
        if (ts.isDefaultClause(clause)) {
            hasDefault = true
            if (i != clauses.length - 1) problem(clause, "a default that isn't the last case")
        } else tests.push(at(clause.expression, P.BITOR))
        let list = [...clause.statements]
        if (!list.length && i < clauses.length - 1) return
        if (list.length == 1 && ts.isBlock(list[0])) list = [...list[0].statements]
        const last = list[list.length - 1]
        if (last && ts.isBreakStatement(last)) list.pop()
        else if (i < clauses.length - 1 && !(last && (ts.isReturnStatement(last) || ts.isContinueStatement(last))))
            problem(clause, "a case that runs on into the next one")
        const nested = n => { if (ts.isBreakStatement(n)) problem(n, '"break" in the middle of a case'); return !isLoop(n) && !ts.isSwitchStatement(n) && !isFunction(n) }
        list.forEach(s => { if (nested(s)) walk(s, nested) })
        if (hasDefault && word == "if") emit("if True:")
        else if (hasDefault) emit("else:")
        else emit(`${word} ${tests.length > 1 ? `${value} in (${tests.join(", ")})` : `${value} == ${tests[0]}`}:`)
        word = "elif"
        tests = []
        depth++
        const start = out.length
        comments(clause)
        block(list)
        if (out.slice(start).every(l => !l.trim() || l.trim()[0] == "#")) emit("pass")
        depth--
    })
}

function enumDeclaration(node) {
    const name = nameOf(symbolOf(node.name))
    for (const m of node.members) {
        comments(m)
        const value = checker.getConstantValue(m)
        const start = out.length
        emit(`${name}_${m.name.text} = ${typeof value == "string" ? pyString(value) : value}`)
        sideComment(m, start)
    }
}

function classDeclaration(node) {
    const name = nameOf(symbolOf(node.name))
    const parent = (node.heritageClauses || []).filter(h => h.token == K.ExtendsKeyword)[0]
    emit("")
    emit(`class ${name}${parent ? `(${plain(parent.types[0].expression)})` : ""}:`)
    depth++
    const start = out.length
    const isStatic = m => (ts.getCombinedModifierFlags(m) & ts.ModifierFlags.Static) != 0
    const fields = node.members.filter(m => ts.isPropertyDeclaration(m) && !isStatic(m))
    const ctor = node.members.find(m => ts.isConstructorDeclaration(m) && m.body)
    const later = []
    for (const m of node.members) if (ts.isPropertyDeclaration(m) && isStatic(m)) later.push(m)

    const setFields = () => {
        for (const p of ctor ? ctor.parameters : [])
            if (ts.getCombinedModifierFlags(p) & (ts.ModifierFlags.AccessibilityModifier | ts.ModifierFlags.Readonly))
                emit(`self.${safeProperty(p.name.text)} = ${nameOf(symbolOf(p.name))}`)
        for (const f of fields) {
            comments(f)
            const at0 = out.length
            const value = f.initializer ? (ts.isArrowFunction(f.initializer) || ts.isFunctionExpression(f.initializer)
                ? functionValue(f.initializer)[0] : plain(f.initializer)) : "None"
            emit(`self.${safeProperty(f.name.text)} = ${value}`)
            sideComment(f, at0)
        }
    }
    if (ctor) {
        comments(ctor)
        const superCall = s => ts.isExpressionStatement(s) && ts.isCallExpression(s.expression) && s.expression.expression.kind == K.SuperKeyword
        const list = [...ctor.body.statements]
        const first = list.length && superCall(list[0]) ? list.shift() : null
        emitFunction(ctor, "__init__", "self", () => {
            if (first) statement(first)
            setFields()
        }, list)
    } else if (fields.length) {
        emit(parent ? "def __init__(self, *args):" : "def __init__(self):")
        depth++
        if (parent) emit("super().__init__(*args)")
        setFields()
        depth--
    }
    for (const m of node.members) {
        if (ts.isMethodDeclaration(m) && m.body) {
            emit("")
            comments(m)
            if (isStatic(m)) emit("@staticmethod")
            emitFunction(m, safeProperty(m.name.text), isStatic(m) ? null : "self")
        } else if (ts.isGetAccessor(m) || ts.isSetAccessor(m)) {
            emit("")
            comments(m)
            emit(ts.isGetAccessor(m) ? "@property" : `@${m.name.text}.setter`)
            emitFunction(m, m.name.text, "self")
        }
    }
    if (out.length == start) emit("pass")
    depth--
    for (const m of later) emit(`${name}.${safeProperty(m.name.text)} = ${m.initializer ? plain(m.initializer) : "None"}`)
    emit("")
}

// ------------------------------------------------------------------ files
// Everything at the top level, with namespaces opened up
function moduleItems(statements) {
    const items = []
    for (const s of statements) {
        if (ts.isModuleDeclaration(s)) {
            if (!s.body) continue
            const inner = ts.isModuleBlock(s.body) ? s.body.statements : [s.body]
            items.push({ title: s })
            items.push(...moduleItems(inner))
        } else items.push({ node: s })
    }
    return items
}
const WAITS = /^(pause|pauseUntil|showLongText|splash|ask|forever)$/

function emitFile(file) {
    out = []
    const items = moduleItems(file.statements)
    const waiting = new Map()       // functions that aren't written yet
    for (const it of items) if (it.node && ts.isFunctionDeclaration(it.node) && it.node.body) waiting.set(symbolOf(it.node.name), it)

    // MakeCode lets code use a function from farther down the file. Python
    // doesn't, so move up the ones that are needed while the game loads.
    const needed = (root, found, seen) => {
        const look = n => {
            if ((ts.isArrowFunction(n) || ts.isFunctionExpression(n)) && ts.isCallExpression(n.parent) &&
                ts.isPropertyAccessExpression(n.parent.expression) && !isArray(n.parent.expression.expression)) return false
            if (!ts.isIdentifier(n)) return
            const s = symbolOf(n)
            if (!s || seen.has(s)) return
            seen.add(s)
            if (isAmbient(s) && WAITS.test(s.name)) found.all = true
            const d = declOf(s)
            if (d && ts.isFunctionDeclaration(d) && d.body) {
                if (waiting.has(s)) found.push(waiting.get(s))
                needed(d.body, found, seen)
            }
        }
        look(root); walk(root, look)
        return found
    }
    const write = it => {
        if (it.done) return
        it.done = true
        if (it.title) {
            emit("")
            comments(it.title)
            emit(`# ---------- ${[...namespacePath(it.title), it.title.name.text].join(".")}`)
            return
        }
        const n = it.node
        if (ts.isFunctionDeclaration(n) || ts.isClassDeclaration(n)) {
            if (ts.isFunctionDeclaration(n)) waiting.delete(symbolOf(n.name))
            emit("")
            statement(n)
            if (ts.isFunctionDeclaration(n)) emit("")
            return
        }
        const found = needed(n, [], new Set())
        for (const f of found.all ? [...waiting.values()] : found) write(f)
        statement(n)
    }
    items.forEach(write)
    return out.join("\n").replace(/\n{3,}/g, "\n\n").trim() + "\n"
}

const results = files.map(f => [f.fileName.replace(/\.ts$/, ".py"), emitFile(f)])
if (fromGallery.size) results.unshift(["_gallery.py", "# From MakeCode Arcade's gallery\n" + [...fromGallery.values()].join("\n") + "\n"])
if (problems.length) finish({ problems })
fs.mkdirSync(outDir, { recursive: true })
for (const [name, text] of results) fs.writeFileSync(path.join(outDir, name), text)
finish({ files: results.map(r => r[0]) })
