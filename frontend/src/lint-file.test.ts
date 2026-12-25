import { afterEach, beforeEach, expect, it, vi } from "vitest";

const answers: Record<string, (rows: unknown[]) => void> = {};
const failures: Record<string, () => void> = {};
vi.mock("./api", () => ({
  default: {
    lint: (_id: string, path: string) =>
      new Promise((resolve, reject) => {
        failures[path] = () => reject(new Error("the connection dropped"));
        answers[path] = (rows) => resolve({ diagnostics: rows });
      }),
  },
}));

const { askLint, lintFile, lintUnlessListed } = await import("./lint-file");
const { get, set } = await import("./store");

const row = (message: string) => ({ message }) as never;
const messages = () => get().lint.map((each) => each.message);
const settled = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => {
  vi.useFakeTimers();
  set({ lint: [] });
});
afterEach(() => vi.useRealTimers());

it("drops the answer for a file left before it came", async () => {
  set({ activePath: "main.tex" });
  void askLint("p", "main.tex");
  set({ activePath: "references.bib" });
  lintFile("p", "references.bib");
  await vi.advanceTimersByTimeAsync(600);

  answers["references.bib"]([row("no journal")]);
  await settled();
  answers["main.tex"]([row("Delete this space")]);
  await settled();

  expect(messages()).toEqual(["no journal"]);
});

it("drops it for a file that has no rows of its own", async () => {
  set({ activePath: "main.tex" });
  void askLint("p", "main.tex");
  set({ activePath: "notes.md" });
  lintFile("p", "notes.md");
  answers["main.tex"]([row("Delete this space")]);
  await settled();
  expect(messages()).toEqual([]);
});

it("does not ask for a file left within the delay", async () => {
  delete answers["left.tex"];
  set({ activePath: "left.tex" });
  lintFile("p", "left.tex");
  set({ activePath: "notes.md" });
  lintFile("p", "notes.md");
  await vi.advanceTimersByTimeAsync(1000);
  expect(answers["left.tex"]).toBeUndefined();
});

it("keeps a file's own rows when checking it again fails, and no other's", async () => {
  set({ activePath: "references.bib" });
  void askLint("p", "references.bib");
  answers["references.bib"]([row("no journal")]);
  await settled();
  void askLint("p", "references.bib");
  failures["references.bib"]();
  await settled();
  expect(messages()).toEqual(["no journal"]);

  set({ activePath: "main.tex" });
  void askLint("p", "main.tex");
  failures["main.tex"]();
  await settled();
  expect(messages()).toEqual([]);
});

it("asks again for a file whose answer came over a figure, and only then", async () => {
  set({ activePath: "main.tex" });
  lintFile("p", "notes.md");
  void askLint("p", "main.tex");
  set({ activePath: "plot.png" });
  answers["main.tex"]([row("Delete this space")]);
  await settled();
  expect(messages()).toEqual([]);

  set({ activePath: "main.tex" });
  lintUnlessListed("p", "main.tex");
  await vi.advanceTimersByTimeAsync(600);
  answers["main.tex"]([row("Delete this space")]);
  await settled();
  expect(messages()).toEqual(["Delete this space"]);

  delete answers["main.tex"];
  lintUnlessListed("p", "main.tex");
  await vi.advanceTimersByTimeAsync(600);
  expect(answers["main.tex"]).toBeUndefined();
});
