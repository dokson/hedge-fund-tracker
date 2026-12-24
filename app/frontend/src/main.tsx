import { createRoot } from "react-dom/client";
import { ThemeProvider } from "next-themes";
import App from "./App.tsx";
import { reloadForNewDeploy } from "./lib/newDeploy";
import "@fontsource-variable/inter";
import "./index.css";

window.addEventListener("vite:preloadError", (event) => {
  if (reloadForNewDeploy()) event.preventDefault();
});

createRoot(document.getElementById("root")!).render(
  <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
    <App />
  </ThemeProvider>,
);
