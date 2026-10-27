#!/usr/bin/env node
/**
 * Writes src/design/tokens.css from .docs/design-system/tokens.json (Phase 9, R17).
 * The output is committed: the build of the frontend does not read .docs/. Run it after
 * every change to tokens.json (`npm run gen:tokens`); src/design/tokens.test.ts
 * fails while the committed file is stale.
 *
 *   node scripts/gen-tokens.mjs           writes the file
 *   node scripts/gen-tokens.mjs --stdout  prints the CSS and writes nothing
 *
 * Output, in this order: the light theme on :root and [data-theme="light"]; the
 * dark theme on [data-theme="dark"] and, with no data-theme (Appearance:
 * Automatic), inside prefers-color-scheme: dark; the accent aliases (default on
 * :root, then one [data-accent] block per accent); the text-size variables
 * (default on :root, then one [data-text-size] block per step); every token that
 * does not change with the theme. The accent aliases are never in a theme
 * block: `:root:not([data-theme])` is more specific than `[data-accent]` and
 * would keep the default accent in the Automatic dark theme.
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const SOURCE = path.resolve(here, '../../.docs/design-system/tokens.json')
const TARGET = path.resolve(here, '../src/design/tokens.css')

const THEMES = ['light', 'dark']
const DEFAULT_ACCENT = 'blue'
const DEFAULT_TEXT_SIZE = 'default'
const ROLES = ['caption', 'secondary', 'body', 'title', 'heading']
const REFERENCE = /^\{([a-z0-9-]+)\}$/

function fail(message) {
  throw new Error(`gen-tokens: ${message}`)
}

/** The accents, in the order tokens.json gives their fills. */
function accentsOf(colors) {
  const accents = []
  for (const token of colors) {
    const fill = /^accent-([a-z]+)-fill$/.exec(token.name)
    if (fill && !REFERENCE.test(token.value.light)) accents.push(fill[1])
  }
  if (!accents.includes(DEFAULT_ACCENT)) fail(`no accent "${DEFAULT_ACCENT}"`)
  return accents
}

/** For an alias (`accent-fill` = `{accent-blue-fill}` in both themes): the
 *  part after the accent name (`fill`). Null for a token with its own value. */
function aliasPart(token) {
  const targets = THEMES.map((theme) => REFERENCE.exec(token.value[theme])?.[1] ?? null)
  if (targets.every((target) => target === null)) return null
  const prefix = `accent-${DEFAULT_ACCENT}-`
  if (targets.some((target) => target !== targets[0]) || !targets[0].startsWith(prefix)) {
    fail(`${token.name}: an alias must name the same ${prefix}<part> token in both themes`)
  }
  const part = targets[0].slice(prefix.length)
  if (token.name !== `accent-${part}`) fail(`${token.name}: the alias of ${prefix}${part} must be named accent-${part}`)
  return part
}

/** The text-size steps, in the order tokens.json gives them. */
function stepsOf(tokens) {
  const steps = []
  for (const token of tokens) {
    const match = /^text-([a-z]+)-([a-z]+)$/.exec(token.name)
    if (!match || !ROLES.includes(match[2])) fail(`unexpected text-size token ${token.name}`)
    if (!steps.includes(match[1])) steps.push(match[1])
  }
  if (!steps.includes(DEFAULT_TEXT_SIZE)) fail(`no text size "${DEFAULT_TEXT_SIZE}"`)
  return steps
}

function block(selector, entries, indent = '') {
  const lines = entries.map(([name, value]) => {
    if (typeof value !== 'string' || value.trim() === '') fail(`--${name} has no value`)
    return `${indent}  --${name}: ${value};`
  })
  return [`${indent}${selector} {`, ...lines, `${indent}}`]
}

function generate(json) {
  const colors = json.color.tokens
  const accents = accentsOf(colors)
  const own = colors.filter((token) => aliasPart(token) === null)
  const parts = colors.map(aliasPart).filter((part) => part !== null)
  const themed = (theme) => [
    ...own.map((token) => [token.name, token.value[theme]]),
    ...json.shadow.tokens.map((token) => [token.name, token.value[theme]]),
  ]
  const accentEntries = (accent) => parts.map((part) => [`accent-${part}`, `var(--accent-${accent}-${part})`])
  const sizeEntries = (step) => [
    ...ROLES.map((role) => [`fs-${role}`, `var(--text-${step}-${role})`]),
    ['fs-mono', `var(--text-${step}-body)`],
  ]
  const fixed = [
    ...json.spacing.tokens,
    ...json.radius.tokens,
    ...json.size.tokens,
    ...json.duration.tokens,
    ...json.easing.tokens,
    ...json.blur.tokens,
    ...json.opacity.tokens,
    ...json.textSize.tokens,
    ...json.zIndex.tokens,
  ].map((token) => [token.name, token.value])
  const fonts = Object.entries(json.type.families).map(([name, value]) => [`font-${name}`, value])

  const light = block(':root, [data-theme="light"]', themed('light'))
  light.splice(1, 0, '  color-scheme: light;')
  const dark = block('[data-theme="dark"]', themed('dark'))
  dark.splice(1, 0, '  color-scheme: dark;')
  const auto = block(':root:not([data-theme])', themed('dark'), '  ')
  auto.splice(1, 0, '    color-scheme: dark;')

  return [
    '/* Generated by scripts/gen-tokens.mjs from .docs/design-system/tokens.json.',
    '   Do not edit: change tokens.json, then run `npm run gen:tokens`. */',
    ...light,
    '',
    ...dark,
    '',
    '@media (prefers-color-scheme: dark) {',
    ...auto,
    '}',
    '',
    ...block(':root', accentEntries(DEFAULT_ACCENT)),
    '',
    ...accents.flatMap((accent) => [...block(`[data-accent="${accent}"]`, accentEntries(accent)), '']),
    ...block(':root', sizeEntries(DEFAULT_TEXT_SIZE)),
    '',
    ...stepsOf(json.textSize.tokens).flatMap((step) => [...block(`[data-text-size="${step}"]`, sizeEntries(step)), '']),
    ...block(':root', [...fixed, ...fonts]),
    '',
  ].join('\n')
}

const css = generate(JSON.parse(readFileSync(SOURCE, 'utf8')))
if (process.argv.includes('--stdout')) {
  process.stdout.write(css)
} else {
  mkdirSync(path.dirname(TARGET), { recursive: true })
  writeFileSync(TARGET, css)
  console.log(`gen-tokens: wrote ${path.relative(process.cwd(), TARGET)}`)
}
