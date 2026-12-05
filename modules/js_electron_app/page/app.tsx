import { useState } from "react";

import { getHelloWorldString } from "../../js_lib/src/hello_world_lib";

export function App() {
  const [clicks, setClicks] = useState(0);

  return (
    <main>
      <h1>{getHelloWorldString()}</h1>
      <p>React runs in an Electron window.</p>
      <button type="button" onClick={() => setClicks(clicks + 1)}>
        Clicked {clicks} times
      </button>
    </main>
  );
}
