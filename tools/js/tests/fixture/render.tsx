import { renderToString } from "react-dom/server";

import { Greeting } from "./greeting";

export function renderGreeting(name: string): string {
  return renderToString(<Greeting name={name} />);
}
