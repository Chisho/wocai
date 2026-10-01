import type { NodeView } from '../api/types'
import { primaryFilePath } from '../inspector/displayPath'

/** The node that shows the file `path`: an Input or a Script on the file, an
 *  agent on its `soul.md`, a stage on its `rules.md`, an Output on the file
 *  it resolves to. Undefined when no node shows it. */
export function nodeForPath(nodes: NodeView[], path: string): NodeView | undefined {
  return nodes.find((node) => primaryFilePath(node) === path)
}

/** The Input or Script node on `path`: deleting its file removes it too
 *  (D5). */
export function fileNodeFor(nodes: NodeView[], path: string): NodeView | undefined {
  return nodes.find((node) => (node.type === 'input' || node.type === 'script') && node.path === path)
}
