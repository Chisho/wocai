/**
 * `Wire<T>` restores a guarantee `generated.ts` cannot express on its own.
 *
 * Every response model in this app is also, in FastAPI's eyes, a shape that
 * COULD be a request body — so a field that only ever carries a default (an
 * empty list, `None`) is marked "not required" in the JSON Schema, and
 * `openapi-typescript` renders it optional (`field?:`). On the wire it is
 * never absent: nothing in the backend calls `response_model_exclude_unset`,
 * so every field of every response model is serialized, defaulted or not
 * (`wocai/store/runstate.py`, `wocai/api/objects.py` and friends — verified
 * by hand, TASK-051b). `Wire<T>` removes exactly the false optionality that
 * artifact leaves behind, deeply, so a nested schema (a run's stages, a
 * turn's steps) needs no separate override — without hand-copying a single
 * field: everything it produces still traces back to `components["schemas"]`
 * in `generated.ts`, so a field the backend adds or removes still moves this
 * type immediately.
 *
 * Never applied to a schema that is genuinely a request body only
 * (`ModelRequest`/`ModelPayload`), where an absent field is a real "leave
 * this alone" instruction, not a generator artifact.
 */
type NonUndefined<T> = T extends undefined ? never : T

export type Wire<T> = T extends (infer U)[]
  ? Wire<U>[]
  : T extends object
    ? { [K in keyof T]-?: Wire<NonUndefined<T[K]>> }
    : T
