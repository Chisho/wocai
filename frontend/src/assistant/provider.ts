import { hostOf } from '../settings/modelForm'

/** The provider of a model entry, as the picker names it: the host of its
 *  base URL (R20). */
export function providerOf(baseUrl: string): string {
  return hostOf(baseUrl)
}
