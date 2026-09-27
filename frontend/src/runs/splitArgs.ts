/**
 * The arguments of a script run, from one line of text, the way a shell
 * splits them: spaces split, single and double quotes group, and a
 * backslash escapes the next character (outside single quotes). No
 * variables, no globs: each argument goes to the script as it is.
 * Unlike a POSIX shell, a backslash inside double quotes also escapes any
 * character, not only `"`, `\`, `$` and a backquote.
 * An unclosed quote throws `Error("unclosed quote")`.
 */
export function splitArgs(text: string): string[] {
  const args: string[] = []
  let current = ''
  // True when the current argument has started, also when it is empty
  // (`""` is one empty argument).
  let started = false
  let quote: '"' | "'" | null = null

  for (let i = 0; i < text.length; i++) {
    const char = text[i]
    if (quote === "'") {
      if (char === "'") quote = null
      else current += char
      continue
    }
    if (char === '\\' && i + 1 < text.length) {
      i += 1
      current += text[i]
      started = true
      continue
    }
    if (quote === '"') {
      if (char === '"') quote = null
      else current += char
      continue
    }
    if (char === '"' || char === "'") {
      quote = char
      started = true
      continue
    }
    if (/\s/.test(char)) {
      if (started) args.push(current)
      current = ''
      started = false
      continue
    }
    current += char
    started = true
  }
  if (quote !== null) throw new Error('unclosed quote')
  if (started) args.push(current)
  return args
}
