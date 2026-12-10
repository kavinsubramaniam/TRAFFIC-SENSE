/**
 * MODULE: main.tsx
 *
 * Purpose:
 *     Frontend entry point: mounts the React app into index.html's #root.
 *
 * Responsibilities:
 *     - Wrap the app in BrowserRouter for client-side routing.
 *     - Wrap it in AuthProvider, which restores the session (from the HTTP-only
 *       cookie) before any page decides what to show.
 *     - Enable React StrictMode, which runs effects twice in development to
 *       surface side-effect bugs (no effect on the production build).
 */

import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import App from "./App";
import { AuthProvider } from "./state/AuthContext";
import "./styles.css";

// StrictMode runs effects twice in development to surface side-effect bugs;
// it has no effect on the production build.
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>
);
