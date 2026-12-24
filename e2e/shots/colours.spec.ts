import { test, expect } from "../fixtures";

/** Not a check -- a look.  The workspace and the settings sheet in each
 *  colour of the Colour setting, in both themes. */

for (const colour of ["classic", "vivid", "olive"]) {
  for (const theme of ["light", "dark"]) {
    test(`${colour}, ${theme}`, async ({ tab }) => {
      await tab.evaluate(({ colour, theme }) => {
        window.localStorage.setItem("nexttex.theme", theme);
        window.localStorage.setItem("nexttex.colour", colour);
      }, { colour, theme });
      await tab.reload();
      await expect(tab.locator(".cm-editor")).toBeVisible({ timeout: 30_000 });
      await expect(tab.locator(".nx-page canvas").first()).toBeVisible({ timeout: 45_000 });
      await tab.waitForTimeout(800);
      await tab.screenshot({ path: `shots/out-colour-${colour}-${theme}.png` });
      await tab.getByTestId("appearance").first().click();
      await expect(tab.getByTestId("settings-sheet")).toBeVisible();
      await tab.waitForTimeout(400);
      await tab.getByTestId("settings-sheet").screenshot({ path: `shots/out-colour-${colour}-${theme}-sheet.png` });
    });
  }
}
