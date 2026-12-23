import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

// jsdom has no modal dialogs: mirror open/close, the close event and focus return.
let opener: Element | null = null;
HTMLDialogElement.prototype.showModal = function () {
    opener = document.activeElement;
    this.open = true;
    this.querySelector<HTMLElement>("input, button")?.focus();
};
HTMLDialogElement.prototype.close = function () {
    if (!this.open) return;
    this.open = false;
    if (opener instanceof HTMLElement) opener.focus();
    this.dispatchEvent(new Event("close"));
};

afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
});
