import { createRoot } from "react-dom/client";

import { Greeting } from "./greeting";
import "./page.css";

const root = document.getElementById("root");
if (root === null) {
  throw new Error("index.html has no #root element");
}
createRoot(root).render(<Greeting name="page" />);
