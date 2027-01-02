import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import fs from "node:fs";
import path from "node:path";

/**
 * Local-only data for the Stage A prototype.
 *  /snapshot/*      -> %LOCALAPPDATA%\LEDitRadar\radar_v2\snapshot  (made by radar_v2/services/snapshot_export.py;
 *                      contains the private municipalities data, so it lives outside the public repository)
 *  /radar-assets/*  -> the existing app's /assets folder (competitor logos, LEDit Radar mark), read-only
 * Nothing here is part of a build: `vite build` never copies these folders.
 */
const SNAPSHOT_DIR = path.join(process.env.LOCALAPPDATA ?? process.env.APPDATA ?? ".", "LEDitRadar", "radar_v2", "snapshot");
const REPO_ASSETS = path.resolve(__dirname, "..", "..", "assets");
/**
 *  /api/*  -> private contacts service (radar_v2/services/radar_service.py, 127.0.0.1:5176). The proxy adds the
 *            per-install token from %LOCALAPPDATA%\LEDitRadar\radar_v2\service.token, so it never reaches the page.
 */
const SERVICE_TOKEN = path.join(process.env.LOCALAPPDATA ?? process.env.APPDATA ?? ".", "LEDitRadar", "radar_v2", "service.token");
const readToken = () => { try { return fs.readFileSync(SERVICE_TOKEN, "utf8").trim(); } catch { return ""; } };
const apiProxy = {
  "/api": {
    target: "http://127.0.0.1:5176",
    changeOrigin: true,
    configure: (proxy: any) => {
      proxy.on("proxyReq", (req: any) => {
        req.removeHeader?.("x-radar-token");
        const t = readToken();
        if (t) req.setHeader("X-Radar-Token", t);
      });
    },
  },
};

const TYPES: Record<string, string> = { ".json": "application/json; charset=utf-8", ".png": "image/png", ".ico": "image/x-icon" };

function localData(): Plugin {
  const serve = (prefix: string, root: string) => (req: any, res: any, next: () => void) => {
    if (!req.url?.startsWith(prefix)) return next();
    const rel = decodeURIComponent(req.url.slice(prefix.length).split("?")[0]);
    const file = path.resolve(root, rel);
    if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.statusCode = 404;
      return res.end("not found");
    }
    res.setHeader("Content-Type", TYPES[path.extname(file)] ?? "application/octet-stream");
    res.setHeader("Cache-Control", "no-store");
    fs.createReadStream(file).pipe(res);
  };
  return {
    name: "ledit-local-data",
    configureServer(server) {
      server.middlewares.use(serve("/snapshot/", SNAPSHOT_DIR));
      server.middlewares.use(serve("/radar-assets/", REPO_ASSETS));
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), localData()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: { host: "127.0.0.1", port: 5174, strictPort: true, proxy: apiProxy },
  preview: { host: "127.0.0.1", port: 5175, proxy: apiProxy },
  build: { target: "es2022", chunkSizeWarningLimit: 1600 },
});
