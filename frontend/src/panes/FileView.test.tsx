import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import FileView from "./FileView";

/** A figure that has loaded is on screen.
 *
 *  The image is hidden until its size is known. An effect used to forget
 *  the size whenever the file changed, and an effect runs after the paint:
 *  a small figure from this machine could load first, so its size was
 *  taken and then forgotten, and nothing brought it back. */

describe("a figure whose load beats React's effects", () => {
  const flags = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
  let before: boolean | undefined;
  let container: HTMLElement;
  let root: ReturnType<typeof createRoot>;
  let watch: MutationObserver;

  beforeEach(() => {
    before = flags.IS_REACT_ACT_ENVIRONMENT;
    flags.IS_REACT_ACT_ENVIRONMENT = false;
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      disconnect() {}
    });
    container = document.body.appendChild(document.createElement("div"));
    // The load answers in the microtask after React touches the page,
    // which is before any effect of that render has run.
    watch = new MutationObserver((records) => {
      const fresh = records.some((record) => record.type === "attributes"
        || [...record.addedNodes].some((node) => (node as Element).querySelector?.("img")
          || node.nodeName === "IMG"));
      if (fresh) container.querySelector("img")?.dispatchEvent(new Event("load"));
    });
    watch.observe(container, { childList: true, subtree: true, attributeFilter: ["src"] });
    root = createRoot(container);
  });

  afterEach(async () => {
    watch.disconnect();
    flags.IS_REACT_ACT_ENVIRONMENT = true;
    act(() => root.unmount());
    flags.IS_REACT_ACT_ENVIRONMENT = before;
    container.remove();
    vi.unstubAllGlobals();
  });

  it("is shown, and so is the next one opened in its place", async () => {
    for (const name of ["a.png", "b.png"]) {
      root.render(<FileView path={name} source={`/${name}`} />);
      await vi.waitFor(() => {
        const image = container.querySelector("img")!;
        expect(image.getAttribute("src")).toBe(`/${name}`);
        expect(image.style.visibility).not.toBe("hidden");
      }, { timeout: 2_000 });
    }
  });
});
