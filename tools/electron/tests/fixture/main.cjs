const { app, BrowserWindow } = require("electron");
const path = require("node:path");

// Keep the data of this app out of the user's profile.
app.setPath("userData", path.join(app.getPath("temp"), "electron-app-fixture"));

app
  .whenReady()
  .then(async () => {
    const window = new BrowserWindow({ show: false });
    await window.loadFile(path.join(__dirname, "page", "index.html"));
    const title = window.webContents.getTitle();
    console.log(
      `fixture: Electron ${process.versions.electron} loaded the page "${title}"`,
    );
    app.exit(title === "fixture page" ? 0 : 1);
  })
  .catch((error) => {
    // The window is hidden, so without this exit a failed load leaves an app
    // that never stops.
    console.error(`fixture: ${error}`);
    app.exit(1);
  });
