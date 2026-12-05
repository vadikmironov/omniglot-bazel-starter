import { useState } from "react";

export function App() {
  const [clicks, setClicks] = useState(0);

  return (
    <main>
      <h1>Hello, World!</h1>
      <p>React runs in an Electron window.</p>
      <button type="button" onClick={() => setClicks(clicks + 1)}>
        Clicked {clicks} times
      </button>
    </main>
  );
}
