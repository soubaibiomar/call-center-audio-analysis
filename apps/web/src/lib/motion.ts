import gsap from "gsap";

/**
 * Restrained entrance motion for the Editorial Glass UI.
 *
 * `reveal`, `revealChildren` and `settle` are React 19 ref callbacks: pass one directly
 * (`ref={reveal}`) so it runs once when the element appears, before the first paint, and is
 * reverted when the element unmounts. Refetches keep the element, so they never replay it.
 *
 * Rules: opacity and transform only; opacity, never visibility, so focus is not lost; never
 * animate an ancestor of a `.glass-chrome` element (its blur would pop) or an element with a
 * CSS `transform` transition (the two would fight).
 */
const ALLOW_MOTION = "(prefers-reduced-motion: no-preference)";
const EASE = "power2.out";
const ENTER_SECONDS = 0.24;
const SETTLE_SECONDS = 0.18;
const STAGGER_SECONDS = 0.04;
const MAX_STAGGER_SECONDS = 0.16;
// Leave no inline style behind: a leftover transform would create a stacking context.
const CLEAR = "transform,opacity";

type Cleanup = () => void;
const nothing: Cleanup = () => {};

/**
 * Runs `animate` only when motion is allowed (and `query`, if given, matches), at most once.
 * Under reduced motion no tween is created, so elements stay in their final state.
 */
export function runReducedMotionSafe(
    scope: Element | null,
    animate: () => void | Cleanup,
    query?: string,
): Cleanup {
    // jsdom has no matchMedia; GSAP would throw there.
    if (!scope || typeof window.matchMedia !== "function") return nothing;
    const mm = gsap.matchMedia();
    let played = false;
    mm.add(
        query ? `${ALLOW_MOTION} and ${query}` : ALLOW_MOTION,
        () => {
            // The query can match again after a resize or a settings change: do not replay.
            if (played) return undefined;
            played = true;
            return animate();
        },
        scope,
    );
    return () => mm.revert();
}

/**
 * Hides the targets at once, then starts the clock on the next frame. Mounting a page can block
 * a frame for a quarter of an entrance; without this the motion would start part-way through.
 */
function enter(targets: Element | Element[], from: gsap.TweenVars): Cleanup {
    const tween = gsap.from(targets, {
        opacity: 0,
        ease: EASE,
        clearProps: CLEAR,
        lazy: false, // hide before the first paint, not on the next tick
        paused: true,
        ...from,
    });
    const start = gsap.ticker.add(() => {
        tween.play();
    }, true);
    return () => gsap.ticker.remove(start);
}

/** Entrance for one heading or panel. */
export function reveal(element: Element | null): Cleanup {
    return runReducedMotionSafe(element, () =>
        enter(element!, { y: 10, duration: ENTER_SECONDS }),
    );
}

/** Staggered entrance for the direct children of a small grid. Not for rows of data. */
export function revealChildren(container: Element | null): Cleanup {
    const children = container ? Array.from(container.children) : [];
    if (!children.length) return nothing;
    return runReducedMotionSafe(container, () =>
        enter(children, {
            y: 10,
            duration: ENTER_SECONDS,
            stagger: Math.min(
                STAGGER_SECONDS,
                MAX_STAGGER_SECONDS / children.length,
            ),
        }),
    );
}

function settleWhen(element: Element | null, query?: string): Cleanup {
    return runReducedMotionSafe(
        element,
        () => enter(element!, { y: -8, duration: SETTLE_SECONDS }),
        query,
    );
}

/** Quick settle for something that appears after an action. */
export function settle(element: Element | null): Cleanup {
    return settleWhen(element);
}

/** The navigation opens as a drawer only below the 760px layout breakpoint. */
export function settleMobileDrawer(element: Element | null): Cleanup {
    return settleWhen(element, "(max-width: 760px)");
}
