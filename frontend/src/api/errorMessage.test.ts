import { describe, expect, it } from 'vitest'

import { ApiError } from './client'
import { errorMessage } from './errorMessage'

describe('errorMessage', () => {
  it("adds the envelope's detail to the message when the server sent one", () => {
    expect(errorMessage(new ApiError(409, 'model_in_use', 'The model is in use', 'demo/extractor'))).toBe(
      'The model is in use — demo/extractor',
    )
  })

  it('gives the message alone when there is no detail', () => {
    expect(errorMessage(new ApiError(400, 'invalid_name', 'Bad name'))).toBe('Bad name')
    expect(errorMessage(new Error('network down'))).toBe('network down')
  })

  it('falls back for something that is not an Error', () => {
    expect(errorMessage('nope')).toBe('Something went wrong')
    expect(errorMessage(undefined, 'Could not save')).toBe('Could not save')
  })
})
