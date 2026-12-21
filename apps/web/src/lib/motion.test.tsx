import { StrictMode } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import gsap from "gsap";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
    reveal,
    revealChildren,
    runReducedMotionSafe,
    settle,
    settleMobileDrawer,
} from "./motion";

function stubMedia({ reduce = false, narrow = false } = {}) {
    vi.stubGlobal(
        "matchMedia",
        vi.fn((query: string) => ({
            media: query,
            matches:
                (query.includes("no-preference") ? !reduce : true) &&
                (query.includes("max-width") ? narrow : true),
            addListener: vi.fn(),
            removeListener: vi.fn(),
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
        })),
    );
}
const tweens = () => gsap.globalTimeline.getChildren(true, true, false);
/** Jump every live tween to its end instead of waiting for real time. */
const finish = () => tweens().forEach((tween) => tween.progress(1));

function Panel() {
    return (
        <section ref={reveal} data-testid="panel">
            Content
        </section>
    );
}

afterEach(() => {
    tweens().forEach((tween) => tween.kill());
});

describe("motion helpers", () => {
    it("do nothing and do not throw without matchMedia (jsdom)", () => {
        expect(typeof window.matchMedia).toBe("undefined");
        const view = render(<Panel />);
        expect(screen.getByTestId("panel")).not.toHaveAttribute("style");
        expect(tweens()).toHaveLength(0);
        expect(() => view.unmount()).not.toThrow();
        expect(() => reveal(null)()).not.toThrow();
        expect(() => revealChildren(null)()).not.toThrow();
    });

    it("create no tween and no inline style under reduced motion", () => {
        stubMedia({ reduce: true, narrow: true });
        render(
            <>
                <Panel />
                <div ref={revealChildren}>
                    <p data-testid="child">Child</p>
                </div>
                <p ref={settle} data-testid="settled">
                    Settled
                </p>
                <p ref={settleMobileDrawer} data-testid="drawer">
                    Drawer
                </p>
            </>,
        );
        expect(tweens()).toHaveLength(0);
        for (const id of ["panel", "child", "settled", "drawer"])
            expect(screen.getByTestId(id)).not.toHaveAttribute("style");
    });

    it("start hidden by opacity only and leave no inline style at the end", () => {
        stubMedia();
        render(<Panel />);
        const panel = screen.getByTestId("panel");
        expect(panel.style.opacity).toBe("0");
        expect(panel.style.visibility).toBe("");
        finish();
        expect(panel.style.cssText).toBe("");
    });

    it("play to the end on their own", async () => {
        stubMedia();
        render(<Panel />);
        const panel = screen.getByTestId("panel");
        expect(panel.style.opacity).toBe("0");
        await waitFor(() => expect(panel.style.cssText).toBe(""));
    });

    it("revert and stop when unmounted mid-animation", () => {
        stubMedia();
        const view = render(<Panel />);
        const panel = screen.getByTestId("panel");
        expect(tweens()).toHaveLength(1);
        view.unmount();
        expect(tweens()).toHaveLength(0);
        expect(panel.style.opacity).toBe("");
    });

    it("leave one live animation after StrictMode mounts twice", () => {
        stubMedia();
        render(
            <StrictMode>
                <Panel />
            </StrictMode>,
        );
        expect(tweens()).toHaveLength(1);
        // Hidden synchronously, so the second mount cannot flash the final state.
        expect(screen.getByTestId("panel").style.opacity).toBe("0");
        finish();
        expect(screen.getByTestId("panel").style.cssText).toBe("");
    });

    it("do not replay when the component renders again", () => {
        stubMedia();
        const view = render(<Panel />);
        finish();
        view.rerender(<Panel />);
        expect(screen.getByTestId("panel").style.cssText).toBe("");
    });

    it("keep a long stagger within the 400 ms budget", () => {
        stubMedia();
        render(
            <div ref={revealChildren}>
                {Array.from({ length: 30 }, (_, index) => (
                    <p key={index}>{index}</p>
                ))}
            </div>,
        );
        const end = Math.max(
            ...tweens().map(
                (tween) =>
                    tween.startTime() +
                    tween.duration() +
                    (tween.parent === gsap.globalTimeline
                        ? 0
                        : (tween.parent?.startTime() ?? 0)),
            ),
        );
        expect(end - gsap.globalTimeline.time()).toBeLessThanOrEqual(0.41);
    });

    it("animate the drawer only on narrow screens", () => {
        const animate = vi.fn();
        const node = document.createElement("div");
        stubMedia({ narrow: false });
        runReducedMotionSafe(node, animate, "(max-width: 760px)")();
        expect(animate).not.toHaveBeenCalled();
        stubMedia({ narrow: true });
        runReducedMotionSafe(node, animate, "(max-width: 760px)")();
        expect(animate).toHaveBeenCalledOnce();
    });
});
