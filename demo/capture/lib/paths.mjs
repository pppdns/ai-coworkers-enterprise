import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

export const DEMO = dirname(dirname(dirname(fileURLToPath(import.meta.url))));
export const REPO = dirname(DEMO);
export const BUILD = join(DEMO, ".build");
