import { join } from "node:path";

import { app, type BrowserWindow, type RelaunchOptions } from "electron";

/**
 * The number of page loads after which the app stops. 0 means no smoke test.
 * `--smoke-test=2` lets a check see one reload.
 */
export const smokeTestLoads: number = app.commandLine.hasSwitch("smoke-test")
  ? Number(app.commandLine.getSwitchValue("smoke-test")) || 1
  : 0;

// The single-instance lock belongs to the data folder. With a data folder of
// their own, smoke tests signal only each other, and not an app that the user
// has open.
if (smokeTestLoads > 0 && !app.commandLine.hasSwitch("user-data-dir")) {
  app.setPath(
    "userData",
    join(app.getPath("temp"), `${app.getName()}-smoke-test`),
  );
}

let loads = 0;

/**
 * The options for `app.relaunch` in a smoke test. The new app gets the number
 * of loads that remain. With the switch of this app, it would count from the
 * start and never stop.
 */
export function smokeTestRelaunch(): RelaunchOptions | undefined {
  if (smokeTestLoads === 0) {
    return undefined;
  }
  const args = process.argv
    .slice(1)
    .filter(
      (arg) => arg !== "--smoke-test" && !arg.startsWith("--smoke-test="),
    );
  return { args: [...args, `--smoke-test=${smokeTestLoads - loads}`] };
}

// This script runs in the page. React fills #root after the load event, so the
// script waits for the content, for 5 seconds at most.
const readRoot = `new Promise((resolve) => {
  const root = document.getElementById("root");
  const start = Date.now();
  const read = () => {
    if (root.innerHTML !== "" || Date.now() - start > 5000) {
      resolve(root.innerHTML);
    } else {
      setTimeout(read, 20);
    }
  };
  read();
})`;

// The Chromium error code of a load that a newer load replaced.
const loadAborted = -3;

export function watchForSmokeTest(window: BrowserWindow): void {
  if (smokeTestLoads === 0) {
    return;
  }
  const contents = window.webContents;

  // `app.exit` destroys the window, and page events can arrive after it. A
  // handler that then uses the window throws, and Electron shows the error in
  // a dialog on the desktop.
  let stopped = false;
  const stop = (code: number): void => {
    stopped = true;
    app.exit(code);
  };

  // The window is hidden, so each failure must stop the app. An app that waits
  // keeps the lock, and the next smoke test only sends it a signal.
  const fail = (reason: unknown): void => {
    if (!stopped) {
      console.error(`smoke-test: ${String(reason)}`);
      stop(1);
    }
  };

  contents.on(
    "did-fail-load",
    (_event, code, description, url, isMainFrame) => {
      if (isMainFrame && code !== loadAborted) {
        fail(`${url} did not load: ${description}`);
      }
    },
  );
  contents.on("did-finish-load", () => {
    if (stopped) {
      return;
    }
    void contents.executeJavaScript(readRoot).then((html: string) => {
      loads += 1;
      const last = html === "" || loads >= smokeTestLoads;
      // If stdout is a pipe, a long line goes out in parts, and a stop before
      // the end of the write cuts the line.
      process.stdout.write(`smoke-test: ${html}\n`, () => {
        if (last) {
          stop(html === "" ? 1 : 0);
        }
      });
    }, fail);
  });
}
