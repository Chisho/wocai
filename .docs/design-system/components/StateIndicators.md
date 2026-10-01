# StateIndicators

The one vocabulary for state: the 14 px stage circle (agent node, stage timeline), the 8 px row dot (lists, toolbar) and the state label.

## Use
- Not started: a thin `text-tertiary` ring. Running: a 2 px `accent-ring` with a center dot and a slow pulse (`duration-pulse`); no pulse with reduce motion. Done: a filled `status-success` circle with a check. Failed: a filled `status-danger` circle with "!".
- The label next to it is `caption-strong` in the same color. Shapes differ for every state, so the state reads without color.
- Two motions in Wocai have no user action: the running pulse, and the Assistant's working spark (see WorkingIndicator). With reduce motion, neither moves.
