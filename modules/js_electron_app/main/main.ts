import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { app, BrowserWindow } from "electron";

import {
  smokeTestLoads,
  smokeTestRelaunch,
  watchForSmokeTest,
} from "./smoke_test";

const pageFile = join(__dirname, "page", "index.html");

function programHash(): string {
  return createHash("sha256").update(readFileSync(__filename)).digest("hex");
}

function openWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 1200,
    height: 800,
    show: smokeTestLoads === 0,
  });
  watchForSmokeTest(window);
  void window.loadFile(pageFile);
  return window;
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  const hashAtStart = programHash();
  let window: BrowserWindow | undefined;

  // A second start of the app stops immediately, and the event arrives here
  // in the first app. In development, that second start is the signal that a
  // build is ready.
  app.on("second-instance", () => {
    if (app.isPackaged) {
      window?.show();
      window?.focus();
    } else if (programHash() !== hashAtStart) {
      app.relaunch(smokeTestRelaunch());
      app.exit(0);
    } else {
      window?.webContents.reloadIgnoringCache();
    }
  });

  app.on("window-all-closed", () => {
    app.quit();
  });

  void app.whenReady().then(() => {
    window = openWindow();
  });
}
