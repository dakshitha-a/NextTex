import api from "./api";
import { get, set, type State } from "./store";

let timer: number | null = null;
let asked = 0;
/** The file whose rows are in the drawer, with its project: every project
 *  has a main.tex. */
let listed: string | null = null;

const key = (projectId: string, path: string) => `${projectId}/${path}`;

function list(projectId: string, path: string, lint: State["lint"]) {
  listed = key(projectId, path);
  set({ lint });
}

/** Ask for a file's rows now, and keep the answer only if it is still the
 *  one wanted: nothing was asked after it, and its file is still in front.
 *
 *  A .tex waits on chktex and a .bib does not, so the answer for the file
 *  just left can arrive after the one for the file opened next.  It used
 *  to replace it, and the drawer listed one file's rows over another.
 *
 *  A check that fails leaves the file's own rows alone, since nothing says
 *  they were put right, and clears away any other file's. */
export async function askLint(projectId: string, path: string) {
  const mine = ++asked;
  const wanted = () => mine === asked && get().activePath === path;
  try {
    const { diagnostics } = await api.lint(projectId, path);
    if (wanted()) list(projectId, path, diagnostics);
  } catch {
    if (wanted() && listed !== key(projectId, path)) list(projectId, path, []);
  }
}

/** chktex for a .tex, the bibliography check for a .bib, nothing for the
 *  rest.  A .tex is asked each time it is opened; a .bib is asked again
 *  after the last keystroke settles (see the editor's `onChange`), because
 *  its check is pure Python over the live text and a row that says a field
 *  is missing should leave when the field is typed. */
export function lintFile(projectId: string, path: string, delay = 600) {
  if (timer !== null) window.clearTimeout(timer);
  timer = null;
  if (!path.endsWith(".tex") && !path.endsWith(".bib")) {
    asked += 1;
    list(projectId, path, []);
    return;
  }
  timer = window.setTimeout(() => {
    timer = null;
    void askLint(projectId, path);
  }, delay);
}

/** Ask for a file that is in front again without having been swapped out,
 *  as after a look at a figure, if its rows never came: the answer was
 *  dropped when it arrived over the figure. */
export function lintUnlessListed(projectId: string, path: string) {
  if (listed !== key(projectId, path)) lintFile(projectId, path);
}
