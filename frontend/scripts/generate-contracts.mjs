import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { compile } from "json-schema-to-typescript";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(scriptDir, "../..");
const schemaPath = path.join(repoRoot, "contracts", "schemas", "sekira.schema.json");
const outputPath = path.join(repoRoot, "frontend", "src", "shared", "contracts", "generated.ts");

const schema = JSON.parse(await readFile(schemaPath, "utf8"));
const output = await compile(schema, "SekiraContracts", {
  cwd: path.dirname(schemaPath),
  bannerComment:
    "/* AUTO-GENERATED from contracts/schemas/sekira.schema.json. Jangan edit manual; jalankan `pnpm contracts:generate`. */",
  additionalProperties: false,
  unreachableDefinitions: true,
  style: {
    singleQuote: true,
    semi: true,
    printWidth: 100,
  },
});

await mkdir(path.dirname(outputPath), { recursive: true });
await writeFile(outputPath, output, "utf8");
console.log(`Generated ${path.relative(repoRoot, outputPath)}`);
