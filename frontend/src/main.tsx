import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "@fontsource-variable/instrument-sans";
import "./index.css";
import { ThemeProvider } from "./lib/theme";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>
);
